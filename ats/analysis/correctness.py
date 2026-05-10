"""Frame-local correctness checks over ATS modules."""

from __future__ import annotations

from dataclasses import dataclass

import z3
from tqdm import tqdm

from ats.backend import column_range_constraints_to_z3, constraint_to_z3, expr_to_z3, simplify_z3_constraints
from ats.ir import AtsModule, Const, ConstraintDomain, Expr, Op, RowConstraint


@dataclass(eq=True, frozen=True)
class CorrectnessCounterexample:
    n_rows: int
    row: int
    model: z3.ModelRef


@dataclass(eq=True, frozen=True)
class CorrectnessCheckResult:
    n_rows: int
    result: z3.CheckSatResult
    counterexample: CorrectnessCounterexample | None = None


def _as_bool(expr):
    return expr if z3.is_bool(expr) else expr != 0


def _true() -> Expr:
    return Const(True)


def _and(*args: Expr) -> Expr:
    return Op("and!", args)


def dump_model(module: AtsModule, model: z3.ModelRef, n_rows: int) -> None:
    columns = [column.name for column in module.columns]
    width = max([len("column"), *[len(column) for column in columns]])
    header = " ".join(["column".ljust(width), *[str(row).rjust(8) for row in range(n_rows)]])
    print(header)
    for column in columns:
        values = [
            str(model.eval(z3.Int(f"{column}_{row}"), model_completion=True)).rjust(8)
            for row in range(n_rows)
        ]
        print(" ".join([column.ljust(width), *values]))


def add_regular_row(module: AtsModule, solver: z3.Solver, row: int) -> None:
    """Add the per-row fragment used by frame-local validation."""

    for column in module.columns:
        solver.add(*column_range_constraints_to_z3(column, row=row))

    for constraint in module.constraints:
        if not isinstance(constraint, RowConstraint):
            raise NotImplementedError(f"cannot check non-row constraint yet: {constraint!r}")
        if constraint.domain != ConstraintDomain.ALL_ROWS:
            continue
        constraint_z3 = constraint_to_z3(constraint, row=row)
        if constraint_z3 is not None:
            solver.add(constraint_z3)


def _checking_solver(assertions, *, simplify_constraints: bool) -> z3.Solver:
    solver = z3.Solver()
    if simplify_constraints:
        solver.add(*simplify_z3_constraints(assertions))
    else:
        solver.add(*assertions)
    return solver


def check_correctness(
    module: AtsModule,
    *,
    spec: Expr,
    frame_start: Expr | None = None,
    frame_stop: Expr | None = None,
    row_limit: int,
    aux_constraints: Expr | None = None,
    frame_precondition: Expr | None = None,
    lookup_filter: Expr | None = None,
    row_wise_spec_check: bool = True,
    simplify_constraints: bool = False,
    raise_on_counterexample: bool = True,
    verbose: bool = True,
    progress: bool = False,
) -> list[CorrectnessCheckResult]:
    """Check that every constructible frame satisfies ``spec``.

    This is intentionally frame-local: like the original EUC checker it adds
    column ranges and all-row constraints while treating frame start/stop as
    analysis assumptions, not as whole-trace first/last-row domains.
    """

    frame_start = frame_start or _true()
    frame_stop = frame_stop or _true()
    has_lookup_filter = lookup_filter is not None
    lookup_filter = lookup_filter or _true()
    if frame_precondition is not None:
        frame_start = _and(frame_start, frame_precondition)

    solver = z3.Solver()
    row = 0
    constructed = False
    results: list[CorrectnessCheckResult] = []
    progress_bar = None
    if progress and not verbose:
        progress_bar = tqdm(total=row_limit, desc=f"correctness {module.name}", unit="frame")

    try:
        while True:
            add_regular_row(module, solver, row)
            if aux_constraints is not None:
                solver.add(_as_bool(expr_to_z3(aux_constraints, row=row)))
            if row == 0:
                solver.add(_as_bool(expr_to_z3(frame_start, row=0)))

            solver.push()
            frame_stop_z3 = _as_bool(expr_to_z3(frame_stop, row=row))
            solver.add(frame_stop_z3)
            checking_solver = _checking_solver(solver.assertions(), simplify_constraints=simplify_constraints)
            result = checking_solver.check()
            n_rows = row + 1
            if verbose:
                print(f"checking frame of {n_rows} row(s): {result}")
            if progress_bar is not None:
                progress_bar.update(1)

            if result == z3.sat:
                constructed = True
                counterexample = _check_spec(
                    module,
                    checking_solver,
                    spec,
                    lookup_filter,
                    n_rows=n_rows,
                    has_lookup_filter=has_lookup_filter,
                    row_wise_spec_check=row_wise_spec_check,
                    verbose=verbose,
                )
                results.append(CorrectnessCheckResult(n_rows, result, counterexample))
                if counterexample is not None:
                    if verbose:
                        print("  counter-example found")
                        dump_model(module, counterexample.model, n_rows)
                    if raise_on_counterexample:
                        raise AssertionError("counter-example")
            elif result == z3.unsat:
                if constructed:
                    if verbose:
                        print(f"  cannot construct frame of {n_rows} row(s); finished")
                    solver.pop()
                    return results
                if verbose:
                    print("  unsat")
            else:
                raise AssertionError(f"unexpected result {result}")

            solver.pop()
            if row + 1 >= row_limit:
                if verbose:
                    print(f"row_limit ({row_limit}) exhausted")
                return results

            solver.add(z3.Not(frame_stop_z3))
            proceed_solver = _checking_solver(solver.assertions(), simplify_constraints=simplify_constraints)
            proceed = proceed_solver.check()
            if proceed == z3.unsat:
                if verbose:
                    print(f"  cannot proceed to frame of {row + 2} rows: !frame_stop{{{row}}} unsat")
                return results
            if proceed != z3.sat:
                raise AssertionError(f"unexpected result {proceed}")
            row += 1
    finally:
        if progress_bar is not None:
            progress_bar.close()


def _check_spec(
    module: AtsModule,
    solver: z3.Solver,
    spec: Expr,
    lookup_filter: Expr,
    *,
    n_rows: int,
    has_lookup_filter: bool,
    row_wise_spec_check: bool,
    verbose: bool,
) -> CorrectnessCounterexample | None:
    active_rows = set(range(n_rows))
    if has_lookup_filter:
        active_rows = set()
        for row in range(n_rows):
            result = solver.check(_as_bool(expr_to_z3(lookup_filter, row=row)))
            if result == z3.sat:
                active_rows.add(row)
            elif result != z3.unsat:
                raise AssertionError(f"unexpected lookup_filter result {result}")
            elif verbose:
                print(f"  spec row {row}: skipped (inactive lookup_filter)")

    if row_wise_spec_check:
        for spec_row in range(n_rows - 1, -1, -1):
            if spec_row not in active_rows:
                continue
            obligation = z3.Implies(
                _as_bool(expr_to_z3(lookup_filter, row=spec_row)),
                _as_bool(expr_to_z3(spec, row=spec_row)),
            )
            result = solver.check(z3.Not(obligation))
            if verbose:
                print(f"  spec row {spec_row}: {result}")
            if result == z3.sat:
                return CorrectnessCounterexample(n_rows, spec_row, solver.model())
            if result != z3.unsat:
                raise AssertionError(f"unexpected result {result}")
        return None

    goal = z3.And(*[
        z3.Implies(
            _as_bool(expr_to_z3(lookup_filter, row=row)),
            _as_bool(expr_to_z3(spec, row=row)),
        )
        for row in sorted(active_rows)
    ])
    result = solver.check(z3.Not(goal))
    if verbose:
        print(f"  whole-frame spec: {result}")
    if result == z3.sat:
        return CorrectnessCounterexample(n_rows, -1, solver.model())
    if result != z3.unsat:
        raise AssertionError(f"unexpected result {result}")
    return None


__all__ = [
    "CorrectnessCheckResult",
    "CorrectnessCounterexample",
    "add_regular_row",
    "check_correctness",
    "dump_model",
]
