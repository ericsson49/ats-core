"""ATS-native satisfying trace generation."""

from __future__ import annotations

import random
from collections.abc import Iterable, Iterator

import z3
from toolz.itertoolz import concat
from tqdm import tqdm

from ats.backend import expr_to_z3, module_row_constraints_to_z3, simplify_z3_constraints
from ats.ir import AtsModule, Const, Expr, Op

from .uniqueness import default_frame_start, default_frame_stop


def _as_bool(expr):
    return expr if z3.is_bool(expr) else expr != 0


def _and(*args: Expr) -> Expr:
    return Op("and!", args)


def _model_int(model: z3.ModelRef, name: str) -> int | None:
    value = model.eval(z3.Int(name), model_completion=True)
    if isinstance(value, z3.z3.IntNumRef):
        return value.as_long()
    return None


def trace_to_json(module: AtsModule, model: z3.ModelRef, n_rows: int) -> dict[str, list[int | None]]:
    return {
        f"{module.name}.{column.name}": [
            _model_int(model, f"{column.name}_{row}")
            for row in range(n_rows)
        ]
        for column in module.columns
    }


def trace_blocking_clause(trace: dict[str, list[int | None]]) -> z3.BoolRef:
    equalities = []
    for column, values in trace.items():
        column_name = column.split(".", 1)[1]
        for row, value in enumerate(values):
            if value is not None:
                equalities.append(z3.Int(f"{column_name}_{row}") == z3.IntVal(value))
    if not equalities:
        return z3.BoolVal(False)
    return z3.Not(z3.And(*equalities))


def mk_trace_shape(module: AtsModule, start: Expr, stop: Expr, n_rows: int) -> tuple[tuple[int, ...], tuple[z3.BoolRef, ...]]:
    """Build a padded trace shape.

    Row 0 is treated as a padding row. The generated frame, when present,
    starts at row 1 and ends at the last row.
    """

    assert n_rows > 0
    row_ids = tuple(range(n_rows))
    constraints: list[z3.BoolRef] = []
    for row in row_ids:
        if row >= 1:
            if row == 1:
                constraints.append(_as_bool(expr_to_z3(start, row=row)))
            if row != n_rows - 1:
                constraints.append(z3.Not(_as_bool(expr_to_z3(stop, row=row))))
            else:
                constraints.append(_as_bool(expr_to_z3(stop, row=row)))
    return row_ids, tuple(constraints)


def trace_shape_generator(module: AtsModule, start: Expr, stop: Expr, max_rows: int):
    for n_rows in range(1, max_rows + 1):
        yield mk_trace_shape(module, start, stop, n_rows)


def _extract_disjuncts(goal: z3.Goal) -> list[list[z3.BoolRef]]:
    disjuncts = []
    for idx in range(len(goal)):
        disj = goal[idx]
        if not (z3.is_const(disj) or disj.decl().name() in {"or", "=", "<=", ">=", "<", ">", "not", "false"}):
            continue
        if disj.decl().name() == "or":
            disjuncts.append([disj.arg(j) for j in range(disj.num_args())])
        else:
            disjuncts.append([disj])
    return disjuncts


def preprocess_constraints(constraints: Iterable[z3.BoolRef]) -> z3.Goal:
    goal = z3.Goal()
    goal.add(*constraints)
    tactic = z3.Tactic("tseitin-cnf")
    result = tactic(goal)
    flattened = z3.Goal()
    for subgoal in result:
        flattened.add(*subgoal)
    return flattened


def select_literals(literals, *, literal_limit: int, seed: int | None = None) -> tuple[z3.BoolRef, ...]:
    ordered = sorted(literals, key=str)
    if len(ordered) <= literal_limit:
        return tuple(ordered)
    rng = random.Random(seed)
    return tuple(sorted(rng.sample(ordered, literal_limit), key=str))


def build_test_constraints(
    module: AtsModule,
    row_ids: tuple[int, ...],
    shape_constraints: tuple[z3.BoolRef, ...],
    *,
    aux_constraints: Expr | None = None,
) -> list[z3.BoolRef]:
    constraints = list(shape_constraints)
    assert row_ids[0] == 0
    assert len(row_ids) == row_ids[-1] + 1

    n_rows = len(row_ids)
    for row in row_ids:
        constraints.extend(module_row_constraints_to_z3(module, row=row, n_rows=n_rows))
        if aux_constraints is not None:
            constraints.append(_as_bool(expr_to_z3(aux_constraints, row=row)))
    return constraints


def check_test_vector(
    module: AtsModule,
    trace: dict[str, list[int | None]],
    *,
    row_ids: tuple[int, ...] | None = None,
    shape_constraints: tuple[z3.BoolRef, ...] = (),
    aux_constraints: Expr | None = None,
) -> None:
    columns = {
        name[len(module.name) + 1:]: values
        for name, values in trace.items()
        if name.startswith(f"{module.name}.")
    }
    col_sizes = {len(values) for values in columns.values()}
    assert len(col_sizes) == 1
    n_rows, = col_sizes
    row_ids = row_ids or tuple(range(n_rows))
    assert len(row_ids) == n_rows

    solver = z3.Solver()
    for col, values in columns.items():
        for row, value in enumerate(values):
            if value is not None:
                solver.add(z3.Int(f"{col}_{row}") == z3.IntVal(value))
    solver.add(*build_test_constraints(module, row_ids, shape_constraints, aux_constraints=aux_constraints))
    assert solver.check() == z3.sat


def mk_test_generator(
    module: AtsModule,
    row_ids: tuple[int, ...],
    shape_constraints: tuple[z3.BoolRef, ...],
    *,
    aux_constraints: Expr | None = None,
    literal_limit: int = 100,
    seed: int | None = None,
    simplify_constraints: bool = True,
    validate: bool = True,
    verbose: bool = True,
) -> Iterator[frozenset[tuple[str, tuple[int | None, ...]]]]:
    n_rows = len(row_ids)
    constraints = build_test_constraints(module, row_ids, shape_constraints, aux_constraints=aux_constraints)

    if simplify_constraints:
        constraints = list(simplify_z3_constraints(constraints))

    solver = z3.Solver()
    solver.add(*constraints)
    if (result := solver.check()) != z3.sat:
        if verbose:
            print(f"no sat ({result})")
        return

    formula = preprocess_constraints(constraints)
    disjuncts = _extract_disjuncts(formula)
    literals = select_literals(
        set(concat(filter(lambda disj: len(disj) > 1, disjuncts))),
        literal_limit=literal_limit,
        seed=seed,
    )

    processed = set()
    emitted = set()
    count = 0
    for literal in [*literals, None]:
        if literal in processed:
            continue
        blocking_clause = None
        solver.push()
        try:
            if literal is not None:
                solver.add(literal)
            if solver.check() == z3.sat:
                model = solver.model()
                trace = trace_to_json(module, model, n_rows)
                if validate:
                    check_test_vector(
                        module,
                        trace,
                        row_ids=row_ids,
                        shape_constraints=shape_constraints,
                        aux_constraints=aux_constraints,
                    )
                frozen_trace = frozenset((key, tuple(value)) for key, value in trace.items())
                if frozen_trace not in emitted:
                    emitted.add(frozen_trace)
                    blocking_clause = trace_blocking_clause(trace)
                    yield frozen_trace
                    count += 1
                for candidate in literals:
                    if model.eval(candidate, model_completion=True):
                        processed.add(candidate)
        finally:
            solver.pop()
        if blocking_clause is not None:
            solver.add(blocking_clause)
    if verbose:
        print(len(disjuncts), len(literals), count)


def generate_tests(
    module: AtsModule,
    *,
    stamp_col: str,
    counter_col: str,
    max_rows: int,
    frame_precondition: Expr | None = None,
    aux_constraints: Expr | None = None,
    frame_start: Expr | None = None,
    frame_stop: Expr | None = None,
    seed: int | None = None,
    simplify_constraints: bool = True,
    verbose: bool = True,
    progress: bool = False,
) -> list[frozenset[tuple[str, tuple[int | None, ...]]]]:
    frame_start = frame_start or default_frame_start(stamp_col, counter_col)
    frame_stop = frame_stop or default_frame_stop(module, stamp_col, counter_col)
    if frame_precondition is not None:
        frame_start = _and(frame_start, frame_precondition)

    test_cases = []
    shapes = list(trace_shape_generator(module, frame_start, frame_stop, max_rows))
    if progress and not verbose:
        shapes = tqdm(shapes, desc=f"testgen {module.name}", unit="shape")
    for row_ids, shape_constraints in shapes:
        if verbose:
            print(f"testing {len(row_ids)}")
        test_cases.extend(
            mk_test_generator(
                module,
                row_ids,
                shape_constraints,
                aux_constraints=aux_constraints,
                seed=seed,
                simplify_constraints=simplify_constraints,
                verbose=verbose,
            )
        )
    return test_cases


__all__ = [
    "build_test_constraints",
    "check_test_vector",
    "generate_tests",
    "mk_test_generator",
    "mk_trace_shape",
    "preprocess_constraints",
    "select_literals",
    "trace_shape_generator",
    "trace_blocking_clause",
    "trace_to_json",
]
