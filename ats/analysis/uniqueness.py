"""Functional uniqueness checks over ATS modules."""

from __future__ import annotations

from dataclasses import dataclass

import z3
from tqdm import tqdm

from ats.backend import column_range_constraints_to_z3, constraint_to_z3, expr_to_z3, simplify_z3_constraints
from ats.ir import AtsModule, Const, ConstraintDomain, Expr, Op, RowConstraint, Shift, Var


@dataclass(eq=True, frozen=True)
class FunctionalDependency:
    in_cols: tuple[str, ...]
    out_cols: tuple[str, ...]


@dataclass(eq=True, frozen=True)
class UniquenessCounterexample:
    n_rows: int
    column: str
    row: int
    model: z3.ModelRef


@dataclass(eq=True, frozen=True)
class UniquenessCheckResult:
    n_rows: int
    column: str
    row: int
    result: z3.CheckSatResult
    counterexample: UniquenessCounterexample | None = None


def _as_bool(expr):
    return expr if z3.is_bool(expr) else expr != 0


def _true() -> Expr:
    return Const(True)


def _eq(left: Expr, right: Expr) -> Expr:
    return Op("eq!", (left, right))


def _neq(left: Expr, right: Expr) -> Expr:
    return Op("neq!", (left, right))


def _and(*args: Expr) -> Expr:
    return Op("and!", args)


def _resolve_column(module: AtsModule, col_name: str) -> str:
    if any(column.name == col_name for column in module.columns):
        return col_name
    for column in module.columns:
        parts = column.name.split("_xor_")
        if any(part.endswith(col_name) for part in parts):
            return column.name
    raise KeyError(f"cannot resolve column {col_name!r} in module {module.name!r}")


def _is_i1_column(module: AtsModule, col_name: str) -> bool:
    resolved = _resolve_column(module, col_name)
    for column in module.columns:
        if column.name == resolved:
            return column.annotation is not None and column.annotation.name == ":I1"
    raise KeyError(f"cannot resolve column {col_name!r} in module {module.name!r}")


def default_frame_start(stamp_col: str, counter_col: str) -> Expr:
    return _and(_eq(Var(stamp_col), Const(1)), _eq(Var(counter_col), Const(0)))


def default_frame_stop(module: AtsModule, stamp_col: str, counter_col: str) -> Expr:
    if _is_i1_column(module, stamp_col):
        return _eq(Shift(Var(counter_col), 1), Const(0))
    return _neq(Var(stamp_col), Shift(Var(stamp_col), 1))


def functional_dependency(in_cols, out_cols) -> FunctionalDependency:
    return FunctionalDependency(tuple(in_cols), tuple(out_cols))


def _add_regular_row(module: AtsModule, solver: z3.Solver, row: int, prefix: str) -> None:
    for column in module.columns:
        solver.add(*column_range_constraints_to_z3(column, row=row, prefix=prefix))

    for constraint in module.constraints:
        if not isinstance(constraint, RowConstraint):
            raise NotImplementedError(f"cannot check non-row constraint yet: {constraint!r}")
        if constraint.domain != ConstraintDomain.ALL_ROWS:
            continue
        constraint_z3 = constraint_to_z3(constraint, row=row, prefix=prefix)
        if constraint_z3 is not None:
            solver.add(constraint_z3)


def _col_ref(prefix: str, col: str, row: int):
    return z3.Int(f"{prefix}{col}_{row}")


def _add_frame_copy(
    module: AtsModule,
    solver: z3.Solver,
    n_rows: int,
    *,
    prefix: str,
    frame_start: Expr,
    frame_stop: Expr,
    aux_constraints: Expr | None,
) -> None:
    for row in range(n_rows):
        _add_regular_row(module, solver, row, prefix=prefix)
        if row == 0:
            solver.add(_as_bool(expr_to_z3(frame_start, row=row, prefix=prefix)))
        if row == n_rows - 1:
            solver.add(_as_bool(expr_to_z3(frame_stop, row=row, prefix=prefix)))
        else:
            solver.add(z3.Not(_as_bool(expr_to_z3(frame_stop, row=row, prefix=prefix))))
        if aux_constraints is not None:
            solver.add(_as_bool(expr_to_z3(aux_constraints, row=row, prefix=prefix)))


def _add_functional_dependency(
    solver: z3.Solver,
    func_dep: FunctionalDependency,
    row: int,
    *,
    left_prefix: str,
    right_prefix: str,
) -> None:
    premise = z3.And(*[
        _col_ref(left_prefix, col, row) == _col_ref(right_prefix, col, row)
        for col in func_dep.in_cols
    ])
    conclusion = z3.And(*[
        _col_ref(left_prefix, col, row) == _col_ref(right_prefix, col, row)
        for col in func_dep.out_cols
    ])
    solver.add(z3.Implies(premise, conclusion))


def _checking_solver(assertions, *, simplify_constraints: bool) -> z3.Solver:
    solver = z3.Solver()
    if simplify_constraints:
        solver.add(*simplify_z3_constraints(assertions))
    else:
        solver.add(*assertions)
    return solver


def dump_two_trace_model(module: AtsModule, model: z3.ModelRef, n_rows: int) -> None:
    columns = [column.name for column in module.columns]
    width = max([len("column"), *[len(prefix + col) for prefix in ("a", "b") for col in columns]])
    header = " ".join(["column".ljust(width), *[str(row).rjust(8) for row in range(n_rows)]])
    print(header)
    for col in columns:
        for prefix in ("a", "b"):
            values = [
                str(model.eval(_col_ref(prefix, col, row), model_completion=True)).rjust(8)
                for row in range(n_rows)
            ]
            print(" ".join([(prefix + col).ljust(width), *values]))


def check_uniqueness(
    module: AtsModule,
    *,
    max_rows: int,
    stamp_col: str,
    counter_col: str,
    input_cols,
    output_cols,
    func_deps=None,
    aux_constraints: Expr | None = None,
    frame_precondition: Expr | None = None,
    frame_start: Expr | None = None,
    frame_stop: Expr | None = None,
    lookup_filter: Expr | None = None,
    simplify_constraints: bool = False,
    raise_on_counterexample: bool = True,
    verbose: bool = True,
    progress: bool = False,
) -> list[UniquenessCheckResult]:
    func_deps = tuple(func_deps or ())
    has_lookup_filter = lookup_filter is not None
    lookup_filter = lookup_filter or _true()

    resolved_stamp_col = _resolve_column(module, stamp_col)
    resolved_counter_col = _resolve_column(module, counter_col)
    resolved_input_cols = tuple(_resolve_column(module, col) for col in input_cols)
    resolved_output_cols = tuple(_resolve_column(module, col) for col in output_cols)

    frame_start = frame_start or default_frame_start(resolved_stamp_col, resolved_counter_col)
    frame_stop = frame_stop or default_frame_stop(module, resolved_stamp_col, resolved_counter_col)
    if frame_precondition is not None:
        frame_start = _and(frame_start, frame_precondition)

    results: list[UniquenessCheckResult] = []
    progress_bar = None
    if verbose:
        print("checking", module.name)
    elif progress:
        total = sum(n_rows * len(resolved_output_cols) for n_rows in range(1, max_rows + 1))
        progress_bar = tqdm(total=total, desc=f"uniqueness {module.name}", unit="query")

    try:
        for n_rows in range(1, max_rows + 1):
            if verbose:
                print(f"  {n_rows} rows")
            solver = z3.Solver()
            _add_frame_copy(
                module,
                solver,
                n_rows,
                prefix="a",
                frame_start=frame_start,
                frame_stop=frame_stop,
                aux_constraints=aux_constraints,
            )
            _add_frame_copy(
                module,
                solver,
                n_rows,
                prefix="b",
                frame_start=frame_start,
                frame_stop=frame_stop,
                aux_constraints=aux_constraints,
            )

            for row in range(n_rows):
                lookup_filter_z3 = _as_bool(expr_to_z3(lookup_filter, row=row, prefix="a"))
                for col in resolved_input_cols:
                    solver.add(z3.Implies(lookup_filter_z3, _col_ref("a", col, row) == _col_ref("b", col, row)))
                for func_dep in func_deps:
                    _add_functional_dependency(solver, func_dep, row, left_prefix="a", right_prefix="b")

            base_assertions = solver.assertions()
            if simplify_constraints:
                base_assertions = tuple(simplify_z3_constraints(base_assertions))

            active_rows = set(range(n_rows))
            if has_lookup_filter:
                active_rows = set()
                for row in range(n_rows):
                    lookup_filter_z3 = _as_bool(expr_to_z3(lookup_filter, row=row, prefix="a"))
                    active_solver = _checking_solver([*base_assertions, lookup_filter_z3], simplify_constraints=simplify_constraints)
                    result = active_solver.check()
                    if result == z3.sat:
                        active_rows.add(row)
                    elif result != z3.unsat:
                        raise AssertionError(f"unexpected lookup_filter result {result}")
                    elif verbose:
                        print(f"  row {row}: lookup_filter unsat")

            for col in resolved_output_cols:
                for row in range(n_rows):
                    if row not in active_rows:
                        if verbose:
                            print(f"  {col}[{row}]: unsat (inactive lookup_filter)")
                        if progress_bar is not None:
                            progress_bar.update(1)
                        results.append(UniquenessCheckResult(n_rows, col, row, z3.unsat, None))
                        continue
                    lookup_filter_z3 = _as_bool(expr_to_z3(lookup_filter, row=row, prefix="a"))
                    differs = z3.Not(z3.Implies(lookup_filter_z3, _col_ref("a", col, row) == _col_ref("b", col, row)))
                    checking_solver = _checking_solver([*base_assertions, differs], simplify_constraints=simplify_constraints)
                    result = checking_solver.check()
                    counterexample = None
                    if verbose:
                        print(f"  {col}[{row}]: {result}")
                    if progress_bar is not None:
                        progress_bar.update(1)
                    if result == z3.sat:
                        counterexample = UniquenessCounterexample(n_rows, col, row, checking_solver.model())
                        if verbose:
                            dump_two_trace_model(module, counterexample.model, n_rows)
                        if raise_on_counterexample:
                            raise AssertionError("counter-example")
                    elif result != z3.unsat:
                        raise AssertionError(f"unexpected result {result}")
                    results.append(UniquenessCheckResult(n_rows, col, row, result, counterexample))
    finally:
        if progress_bar is not None:
            progress_bar.close()

    return results


__all__ = [
    "FunctionalDependency",
    "UniquenessCheckResult",
    "UniquenessCounterexample",
    "check_uniqueness",
    "default_frame_start",
    "default_frame_stop",
    "dump_two_trace_model",
    "functional_dependency",
]
