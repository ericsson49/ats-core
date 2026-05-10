import z3

from ats.analysis import check_correctness
from ats.ir import AtsModule, Column, Const, Op, RowConstraint, Var


def test_check_correctness_accepts_matching_spec():
    module = AtsModule(
        name="toy",
        columns=(Column("X"), Column("Y")),
        constraints=(
            RowConstraint(Op("eq!", (Var("Y"), Op("+", (Var("X"), Const(1)))))),
        ),
    )

    results = check_correctness(
        module,
        spec=Op("eq!", (Var("Y"), Op("+", (Var("X"), Const(1))))),
        frame_start=Const(True),
        frame_stop=Const(True),
        row_limit=1,
        raise_on_counterexample=False,
        verbose=False,
    )

    assert len(results) == 1
    assert results[0].result == z3.sat
    assert results[0].counterexample is None


def test_check_correctness_reports_counterexample():
    module = AtsModule(
        name="toy",
        columns=(Column("X"), Column("Y")),
        constraints=(
            RowConstraint(Op("eq!", (Var("Y"), Op("+", (Var("X"), Const(1)))))),
        ),
    )

    results = check_correctness(
        module,
        spec=Op("eq!", (Var("Y"), Var("X"))),
        frame_start=Const(True),
        frame_stop=Const(True),
        row_limit=1,
        raise_on_counterexample=False,
        verbose=False,
    )

    assert len(results) == 1
    assert results[0].counterexample is not None
    assert results[0].counterexample.row == 0


def test_check_correctness_uses_aux_constraints():
    module = AtsModule(name="toy", columns=(Column("X"),))

    results = check_correctness(
        module,
        spec=Op("eq!", (Var("X"), Const(1))),
        frame_start=Const(True),
        frame_stop=Const(True),
        row_limit=1,
        aux_constraints=Op("eq!", (Var("X"), Const(1))),
        raise_on_counterexample=False,
        verbose=False,
    )

    assert len(results) == 1
    assert results[0].counterexample is None


def test_check_correctness_uses_lookup_filter_as_row_selector():
    module = AtsModule(
        name="toy",
        columns=(Column("DONE"), Column("X")),
        constraints=(RowConstraint(Op("eq!", (Var("DONE"), Const(0)))),),
    )

    results = check_correctness(
        module,
        spec=Op("eq!", (Var("X"), Const(1))),
        frame_start=Const(True),
        frame_stop=Const(True),
        row_limit=1,
        lookup_filter=Op("eq!", (Var("DONE"), Const(1))),
        raise_on_counterexample=False,
        verbose=False,
    )

    assert len(results) == 1
    assert results[0].counterexample is None
