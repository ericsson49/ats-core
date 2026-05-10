import z3

from ats.analysis import check_uniqueness
from ats.ir import AtsModule, Column, Const, Op, RowConstraint, Var


def test_check_uniqueness_accepts_functional_output():
    module = AtsModule(
        name="toy",
        columns=(
            Column("STAMP"),
            Column("CT"),
            Column("X"),
            Column("Y"),
        ),
        constraints=(
            RowConstraint(Op("eq!", (Var("Y"), Op("+", (Var("X"), Const(1)))))),
        ),
    )

    results = check_uniqueness(
        module,
        max_rows=1,
        stamp_col="STAMP",
        counter_col="CT",
        input_cols=["X"],
        output_cols=["Y"],
        frame_start=Const(True),
        frame_stop=Const(True),
        raise_on_counterexample=False,
        verbose=False,
    )

    assert len(results) == 1
    assert results[0].result == z3.unsat
    assert results[0].counterexample is None


def test_check_uniqueness_reports_non_functional_output():
    module = AtsModule(
        name="toy",
        columns=(
            Column("STAMP"),
            Column("CT"),
            Column("X"),
            Column("Y"),
        ),
    )

    results = check_uniqueness(
        module,
        max_rows=1,
        stamp_col="STAMP",
        counter_col="CT",
        input_cols=["X"],
        output_cols=["Y"],
        frame_start=Const(True),
        frame_stop=Const(True),
        raise_on_counterexample=False,
        verbose=False,
    )

    assert len(results) == 1
    assert results[0].result == z3.sat
    assert results[0].counterexample is not None


def test_check_uniqueness_uses_simplifier_when_requested():
    module = AtsModule(
        name="toy",
        columns=(
            Column("STAMP"),
            Column("CT"),
            Column("X"),
            Column("TMP"),
            Column("Y"),
        ),
        constraints=(
            RowConstraint(Op("eq!", (Var("TMP"), Var("X")))),
            RowConstraint(Op("eq!", (Var("Y"), Op("+", (Var("TMP"), Const(1)))))),
        ),
    )

    results = check_uniqueness(
        module,
        max_rows=1,
        stamp_col="STAMP",
        counter_col="CT",
        input_cols=["X"],
        output_cols=["Y"],
        frame_start=Const(True),
        frame_stop=Const(True),
        simplify_constraints=True,
        raise_on_counterexample=False,
        verbose=False,
    )

    assert len(results) == 1
    assert results[0].result == z3.unsat


def test_check_uniqueness_simplifies_row_specific_lookup_filter_contradiction():
    module = AtsModule(
        name="toy",
        columns=(
            Column("STAMP"),
            Column("CT"),
            Column("X"),
            Column("Y"),
        ),
        constraints=(
            RowConstraint(Op("eq!", (Var("Y"), Var("X")))),
        ),
    )

    results = check_uniqueness(
        module,
        max_rows=3,
        stamp_col="STAMP",
        counter_col="CT",
        input_cols=["X"],
        output_cols=["Y"],
        frame_start=Const(True),
        frame_stop=Const(True),
        lookup_filter=Op("eq!", (Var("CT"), Const(2))),
        simplify_constraints=True,
        raise_on_counterexample=False,
        verbose=False,
    )

    assert len(results) == 6
    assert all(result.result == z3.unsat for result in results)


def test_check_uniqueness_skips_rows_where_lookup_filter_is_impossible():
    module = AtsModule(
        name="toy",
        columns=(
            Column("STAMP"),
            Column("CT"),
            Column("X"),
            Column("Y"),
        ),
        constraints=(
            RowConstraint(Op("eq!", (Var("CT"), Const(0)))),
        ),
    )

    results = check_uniqueness(
        module,
        max_rows=1,
        stamp_col="STAMP",
        counter_col="CT",
        input_cols=["X"],
        output_cols=["Y"],
        frame_start=Const(True),
        frame_stop=Const(True),
        lookup_filter=Op("eq!", (Var("CT"), Const(1))),
        simplify_constraints=True,
        raise_on_counterexample=False,
        verbose=False,
    )

    assert len(results) == 1
    assert results[0].result == z3.unsat
    assert results[0].counterexample is None
