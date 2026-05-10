import pytest
import z3

from ats.analysis import check_test_vector, generate_tests, mk_test_generator, mk_trace_shape, select_literals
from ats.ir import AtsModule, Column, Const, Op, RowConstraint, Var


def test_generate_tests_produces_valid_ats_trace():
    module = AtsModule(
        name="toy",
        columns=(Column("STAMP"), Column("CT"), Column("X")),
        constraints=(RowConstraint(Op("eq!", (Var("X"), Const(7)))),),
    )

    test_cases = generate_tests(
        module,
        stamp_col="STAMP",
        counter_col="CT",
        max_rows=1,
        frame_start=Const(True),
        frame_stop=Const(True),
    )

    assert test_cases
    trace = dict(test_cases[0])
    assert trace["toy.X"] == (7,)
    check_test_vector(module, {key: list(value) for key, value in trace.items()})


def test_generate_tests_uses_simplifier_by_default():
    module = AtsModule(
        name="toy",
        columns=(Column("STAMP"), Column("CT"), Column("X"), Column("Y")),
        constraints=(
            RowConstraint(Op("eq!", (Var("X"), Var("Y")))),
            RowConstraint(Op("eq!", (Var("Y"), Const(9)))),
        ),
    )

    test_cases = generate_tests(
        module,
        stamp_col="STAMP",
        counter_col="CT",
        max_rows=1,
        frame_start=Const(True),
        frame_stop=Const(True),
    )

    assert test_cases
    trace = dict(test_cases[0])
    assert trace["toy.X"] == (9,)
    assert trace["toy.Y"] == (9,)


def test_check_test_vector_replays_shape_and_aux_constraints():
    module = AtsModule(
        name="toy",
        columns=(Column("STAMP"), Column("CT"), Column("X")),
    )
    row_ids, shape_constraints = mk_trace_shape(module, Const(True), Const(True), 1)
    bad_trace = {
        "toy.STAMP": [0],
        "toy.CT": [0],
        "toy.X": [2],
    }

    with pytest.raises(AssertionError):
        check_test_vector(
            module,
            bad_trace,
            row_ids=row_ids,
            shape_constraints=shape_constraints,
            aux_constraints=Op("eq!", (Var("X"), Const(1))),
        )


def test_select_literals_is_stable_with_seed():
    x = z3.Int("x")
    literals = {x == value for value in range(10)}

    first = select_literals(literals, literal_limit=4, seed=123)
    second = select_literals(literals, literal_limit=4, seed=123)

    assert tuple(map(str, first)) == tuple(map(str, second))


def test_mk_test_generator_blocks_duplicate_traces():
    module = AtsModule(
        name="toy",
        columns=(Column("STAMP"), Column("CT"), Column("X")),
    )
    shape_constraints = (
        z3.Int("STAMP_0") == 0,
        z3.Int("CT_0") == 0,
        z3.Or(z3.Int("X_0") == 1, z3.Int("X_0") == 2),
    )

    test_cases = list(
        mk_test_generator(
            module,
            row_ids=(0,),
            shape_constraints=shape_constraints,
            literal_limit=10,
            validate=True,
        )
    )

    traces = [dict(test_case) for test_case in test_cases]
    values = sorted(trace["toy.X"] for trace in traces)
    assert values == [(1,), (2,)]
    assert len(test_cases) == len(set(test_cases))
