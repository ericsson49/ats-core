"""Inductive proving for row-level ATS properties."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import z3

from ats.backend import column_range_constraints_to_z3, constraint_to_z3, expr_to_z3
from ats.ir import AtsModule, ConstraintDomain, Expr, RowConstraint


InductionDirection = Literal["forward", "backward"]


@dataclass(eq=True, frozen=True)
class InductiveCounterexample:
    phase: Literal["base", "step"]
    row: int
    model: z3.ModelRef


@dataclass(eq=True, frozen=True)
class InductiveProofResult:
    direction: InductionDirection
    k: int
    base_result: z3.CheckSatResult
    step_result: z3.CheckSatResult
    counterexample: InductiveCounterexample | None = None

    @property
    def proved(self) -> bool:
        return self.base_result == z3.unsat and self.step_result == z3.unsat


def _as_bool(expr):
    return expr if z3.is_bool(expr) else expr != 0


def _row_obligation(property: Expr, row: int, *, row_filter: Expr | None = None, prefix: str = "") -> z3.BoolRef:
    property_z3 = _as_bool(expr_to_z3(property, row=row, prefix=prefix))
    if row_filter is None:
        return property_z3
    return z3.Implies(_as_bool(expr_to_z3(row_filter, row=row, prefix=prefix)), property_z3)


def _add_domain_rows(
    module: AtsModule,
    solver: z3.Solver,
    n_rows: int,
    *,
    include_first: bool,
    include_last: bool,
) -> None:
    for row in range(n_rows):
        for column in module.columns:
            solver.add(*column_range_constraints_to_z3(column, row=row))
        for constraint in module.constraints:
            if not isinstance(constraint, RowConstraint):
                raise NotImplementedError(f"cannot lower non-row constraint to Z3 yet: {constraint!r}")
            if constraint.domain == ConstraintDomain.FIRST_ROW and not include_first:
                continue
            if constraint.domain == ConstraintDomain.LAST_ROW and not include_last:
                continue
            constraint_z3 = constraint_to_z3(
                constraint,
                row=row,
                n_rows=n_rows if include_last else None,
            )
            if constraint_z3 is not None:
                solver.add(constraint_z3)


def _check_base(
    module: AtsModule,
    property: Expr,
    *,
    direction: InductionDirection,
    k: int,
    row_filter: Expr | None,
) -> tuple[z3.CheckSatResult, InductiveCounterexample | None]:
    solver = z3.Solver()
    _add_domain_rows(
        module,
        solver,
        k,
        include_first=direction == "forward",
        include_last=direction == "backward",
    )
    rows = range(k) if direction == "forward" else reversed(range(k))
    for row in rows:
        solver.push()
        try:
            solver.add(z3.Not(_row_obligation(property, row, row_filter=row_filter)))
            result = solver.check()
            if result == z3.sat:
                return result, InductiveCounterexample("base", row, solver.model())
            if result != z3.unsat:
                return result, None
        finally:
            solver.pop()
    return z3.unsat, None


def _check_step(
    module: AtsModule,
    property: Expr,
    *,
    direction: InductionDirection,
    k: int,
    row_filter: Expr | None,
) -> tuple[z3.CheckSatResult, InductiveCounterexample | None]:
    solver = z3.Solver()
    _add_domain_rows(module, solver, k + 1, include_first=False, include_last=False)

    if direction == "forward":
        assumed_rows = range(k)
        target_row = k
    elif direction == "backward":
        assumed_rows = range(1, k + 1)
        target_row = 0
    else:
        raise ValueError(f"unsupported induction direction: {direction!r}")

    for row in assumed_rows:
        solver.add(_row_obligation(property, row, row_filter=row_filter))
    solver.add(z3.Not(_row_obligation(property, target_row, row_filter=row_filter)))
    result = solver.check()
    counterexample = None
    if result == z3.sat:
        counterexample = InductiveCounterexample("step", target_row, solver.model())
    return result, counterexample


def prove_inductive(
    module: AtsModule,
    property: Expr,
    *,
    direction: InductionDirection = "forward",
    k: int = 1,
    row_filter: Expr | None = None,
    raise_on_counterexample: bool = True,
) -> InductiveProofResult:
    """Prove a row-level property by forward or backward k-induction."""

    if k < 1:
        raise ValueError("k must be at least 1")
    if direction not in ("forward", "backward"):
        raise ValueError(f"unsupported induction direction: {direction!r}")

    base_result, base_counterexample = _check_base(
        module,
        property,
        direction=direction,
        k=k,
        row_filter=row_filter,
    )
    if base_counterexample is not None:
        result = InductiveProofResult(direction, k, base_result, z3.unknown, base_counterexample)
        if raise_on_counterexample:
            raise AssertionError("base counter-example")
        return result
    if base_result != z3.unsat:
        return InductiveProofResult(direction, k, base_result, z3.unknown, None)

    step_result, step_counterexample = _check_step(
        module,
        property,
        direction=direction,
        k=k,
        row_filter=row_filter,
    )
    result = InductiveProofResult(direction, k, base_result, step_result, step_counterexample)
    if step_counterexample is not None and raise_on_counterexample:
        raise AssertionError("step counter-example")
    return result


check_inductive = prove_inductive


__all__ = [
    "InductionDirection",
    "InductiveCounterexample",
    "InductiveProofResult",
    "check_inductive",
    "prove_inductive",
]
