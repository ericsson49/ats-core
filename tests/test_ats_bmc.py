import z3

from ats.analysis import bounded_model_check
from ats.ir import AtsModule, Column, Const, ConstraintDomain, Op, RowConstraint, Var


def test_bounded_model_check_applies_last_row_constraints():
    module = AtsModule(
        name="toy",
        columns=(Column("X"),),
        constraints=(
            RowConstraint(Op("eq!", (Var("X"), Const(1))), domain=ConstraintDomain.LAST_ROW),
        ),
    )

    results = bounded_model_check(
        module,
        Op("eq!", (Var("X"), Const(1))),
        max_rows=2,
        check_rows="last",
        raise_on_counterexample=False,
    )

    assert len(results) == 2
    assert all(result.result == z3.unsat for result in results)
    assert all(result.counterexample is None for result in results)


def test_bounded_model_check_reports_row_counterexample():
    module = AtsModule(
        name="toy",
        columns=(Column("X"),),
        constraints=(
            RowConstraint(Op("eq!", (Var("X"), Const(1))), domain=ConstraintDomain.LAST_ROW),
        ),
    )

    results = bounded_model_check(
        module,
        Op("eq!", (Var("X"), Const(1))),
        max_rows=2,
        check_rows="all",
        raise_on_counterexample=False,
    )

    assert results[0].counterexample is None
    assert results[1].result == z3.sat
    assert results[1].counterexample is not None
    assert results[1].counterexample.row == 0


def test_bounded_model_check_uses_row_filter():
    module = AtsModule(
        name="toy",
        columns=(Column("ACTIVE"), Column("X")),
        constraints=(RowConstraint(Op("eq!", (Var("ACTIVE"), Const(0)))),),
    )

    results = bounded_model_check(
        module,
        Op("eq!", (Var("X"), Const(1))),
        max_rows=2,
        row_filter=Op("eq!", (Var("ACTIVE"), Const(1))),
        raise_on_counterexample=False,
    )

    assert all(result.result == z3.unsat for result in results)
    assert all(result.counterexample is None for result in results)
