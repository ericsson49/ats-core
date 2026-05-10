"""Bounded model checking for row-level ATS properties."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import z3

from ats.backend import expr_to_z3, module_row_constraints_to_z3
from ats.ir import AtsModule, Expr


CheckRows = Literal["all", "first", "last"]


@dataclass(eq=True, frozen=True)
class BoundedCounterexample:
    n_rows: int
    row: int
    model: z3.ModelRef


@dataclass(eq=True, frozen=True)
class BoundedCheckResult:
    n_rows: int
    result: z3.CheckSatResult
    counterexample: BoundedCounterexample | None = None


def _as_bool(expr):
    return expr if z3.is_bool(expr) else expr != 0


def _selected_rows(n_rows: int, check_rows: CheckRows) -> tuple[int, ...]:
    match check_rows:
        case "all":
            return tuple(range(n_rows))
        case "first":
            return (0,)
        case "last":
            return (n_rows - 1,)
        case _:
            raise ValueError(f"unsupported row selection: {check_rows!r}")


def _row_obligation(property: Expr, row: int, *, row_filter: Expr | None = None, prefix: str = "") -> z3.BoolRef:
    property_z3 = _as_bool(expr_to_z3(property, row=row, prefix=prefix))
    if row_filter is None:
        return property_z3
    return z3.Implies(_as_bool(expr_to_z3(row_filter, row=row, prefix=prefix)), property_z3)


def bounded_model_check(
    module: AtsModule,
    property: Expr,
    *,
    max_rows: int,
    row_filter: Expr | None = None,
    check_rows: CheckRows = "all",
    raise_on_counterexample: bool = True,
) -> tuple[BoundedCheckResult, ...]:
    """Check a row-level property over all traces up to ``max_rows`` rows.

    Each bounded trace includes column ranges and row constraints for every row.
    ``FIRST_ROW`` constraints are applied at row 0, and ``LAST_ROW`` constraints
    are applied at row ``n_rows - 1`` for each checked trace length.
    """

    if max_rows < 1:
        raise ValueError("max_rows must be at least 1")

    results: list[BoundedCheckResult] = []
    for n_rows in range(1, max_rows + 1):
        solver = z3.Solver()
        for row in range(n_rows):
            solver.add(*module_row_constraints_to_z3(module, row=row, n_rows=n_rows))

        constructible = solver.check()
        if constructible != z3.sat:
            results.append(BoundedCheckResult(n_rows, constructible, None))
            continue

        counterexample = None
        result = z3.unsat
        for row in reversed(_selected_rows(n_rows, check_rows)):
            solver.push()
            try:
                solver.add(z3.Not(_row_obligation(property, row, row_filter=row_filter)))
                result = solver.check()
                if result == z3.sat:
                    counterexample = BoundedCounterexample(n_rows, row, solver.model())
                    break
                if result != z3.unsat:
                    break
            finally:
                solver.pop()

        if counterexample is not None and raise_on_counterexample:
            raise AssertionError("counter-example")
        results.append(BoundedCheckResult(n_rows, result, counterexample))

    return tuple(results)


__all__ = [
    "BoundedCheckResult",
    "BoundedCounterexample",
    "bounded_model_check",
]
