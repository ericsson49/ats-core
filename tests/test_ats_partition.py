from ats.ir import Const, Op, Var
from ats.partition import (
    Cube,
    Dnf,
    EqAtom,
    and_,
    atom,
    conditions_to_expr,
    expr_to_dnf,
    expr_to_formula,
    formula_to_dnf,
    formula_to_expr,
    not_,
    or_,
    value_partition,
)


def test_cube_combination_detects_conflicts():
    left = Cube((EqAtom("INST", 26),))
    right = Cube((EqAtom("ARG", 0),))
    conflict = Cube((EqAtom("INST", 27),))

    assert left.combine(right) == Cube((EqAtom("ARG", 0), EqAtom("INST", 26)))
    assert left.combine(conflict) is None


def test_expr_to_dnf_expands_disjunction_of_cubes():
    expr = Op(
        "and!",
        (
            Op("eq!", (Var("INST"), Const(26))),
            Op("or!", (Op("eq!", (Var("ARG"), Const(0))), Op("eq!", (Var("ARG"), Const(1))))),
        ),
    )

    assert expr_to_dnf(expr) == Dnf((
        Cube((EqAtom("ARG", 0), EqAtom("INST", 26))),
        Cube((EqAtom("ARG", 1), EqAtom("INST", 26))),
    ))


def test_conditions_to_expr_prefers_cube_dnf():
    expr = conditions_to_expr((
        Op("eq!", (Var("INST"), Const(26))),
        Op("eq!", (Var("ARG"), Const(0))),
    ))

    assert expr == Op(
        "and!",
        (
            Op("eq!", (Var("ARG"), Const(0))),
            Op("eq!", (Var("INST"), Const(26))),
        ),
    )


def test_conditions_to_expr_falls_back_for_non_cube_predicates():
    expr = conditions_to_expr((Op("eq!", (Var("INST"), Const(26))), Op("<", (Var("ARG"), Const(0)))))

    assert expr == Op("and!", (Op("eq!", (Var("INST"), Const(26))), Op("<", (Var("ARG"), Const(0)))))


def test_value_partition_builds_equality_cases():
    assert value_partition("ARG", (0, 1), name_prefix="arg") == (
        ("arg_0", Op("eq!", (Var("ARG"), Const(0)))),
        ("arg_1", Op("eq!", (Var("ARG"), Const(1)))),
    )


def test_partition_formula_is_logic_over_equality_atoms():
    formula = and_(
        atom("INST", 26),
        or_(atom("ARG", 0), atom("ARG", 1)),
    )

    assert formula_to_dnf(formula) == Dnf((
        Cube((EqAtom("ARG", 0), EqAtom("INST", 26))),
        Cube((EqAtom("ARG", 1), EqAtom("INST", 26))),
    ))
    assert formula_to_expr(formula) == Op(
        "or!",
        (
            Op("and!", (Op("eq!", (Var("ARG"), Const(0))), Op("eq!", (Var("INST"), Const(26))))),
            Op("and!", (Op("eq!", (Var("ARG"), Const(1))), Op("eq!", (Var("INST"), Const(26))))),
        ),
    )


def test_negated_partition_formula_stays_as_logic_when_not_positive_cube_dnf():
    formula = and_(atom("INST", 26), not_(atom("ARG", 0)))

    assert formula_to_dnf(formula) is None
    assert formula_to_expr(formula) == Op(
        "and!",
        (
            Op("eq!", (Var("INST"), Const(26))),
            Op("not!", (Op("eq!", (Var("ARG"), Const(0))),)),
        ),
    )


def test_expr_to_formula_accepts_logic_over_equality_atoms():
    expr = Op(
        "and!",
        (
            Op("eq!", (Var("INST"), Const(26))),
            Op("not!", (Op("eq!", (Var("ARG"), Const(0))),)),
        ),
    )

    assert expr_to_formula(expr) == and_(atom("INST", 26), not_(atom("ARG", 0)))
