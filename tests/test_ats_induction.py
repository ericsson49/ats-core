import z3

from ats.analysis import prove_inductive
from ats.ir import AtsModule, Column, Const, ConstraintDomain, Op, RowConstraint, Shift, Var


def test_prove_inductive_accepts_forward_invariant():
    module = AtsModule(
        name="counter",
        columns=(Column("X"),),
        constraints=(
            RowConstraint(Op("eq!", (Var("X"), Const(0))), domain=ConstraintDomain.FIRST_ROW),
            RowConstraint(Op("eq!", (Shift(Var("X"), 1), Op("+", (Var("X"), Const(1)))))),
        ),
    )

    result = prove_inductive(
        module,
        Op(">=", (Var("X"), Const(0))),
        direction="forward",
        raise_on_counterexample=False,
    )

    assert result.proved
    assert result.base_result == z3.unsat
    assert result.step_result == z3.unsat
    assert result.counterexample is None


def test_prove_inductive_reports_forward_step_counterexample():
    module = AtsModule(
        name="counter",
        columns=(Column("X"),),
        constraints=(
            RowConstraint(Op("eq!", (Var("X"), Const(0))), domain=ConstraintDomain.FIRST_ROW),
            RowConstraint(Op("eq!", (Shift(Var("X"), 1), Op("+", (Var("X"), Const(1)))))),
        ),
    )

    result = prove_inductive(
        module,
        Op("eq!", (Var("X"), Const(0))),
        direction="forward",
        raise_on_counterexample=False,
    )

    assert not result.proved
    assert result.step_result == z3.sat
    assert result.counterexample is not None
    assert result.counterexample.phase == "step"
    assert result.counterexample.row == 1


def test_prove_inductive_accepts_backward_invariant():
    module = AtsModule(
        name="countdown",
        columns=(Column("X"),),
        constraints=(
            RowConstraint(Op("eq!", (Var("X"), Const(0))), domain=ConstraintDomain.LAST_ROW),
            RowConstraint(Op("eq!", (Var("X"), Op("+", (Shift(Var("X"), 1), Const(1)))))),
        ),
    )

    result = prove_inductive(
        module,
        Op(">=", (Var("X"), Const(0))),
        direction="backward",
        raise_on_counterexample=False,
    )

    assert result.proved
    assert result.base_result == z3.unsat
    assert result.step_result == z3.unsat
    assert result.counterexample is None
