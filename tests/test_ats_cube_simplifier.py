from ats.analysis import partition_formula_substitutions, simplify_expr_with_partition_formula
from ats.ir import Const, Op, Var
from ats.partition import and_, atom, or_


def test_partition_formula_substitutions_extracts_single_positive_cube():
    formula = and_(atom("INST", 26), atom("ARG", 3))

    assert partition_formula_substitutions(formula) == {
        "ARG": Const(3),
        "INST": Const(26),
    }


def test_partition_formula_substitutions_ignores_disjunctions():
    formula = or_(atom("INST", 26), atom("INST", 27))

    assert partition_formula_substitutions(formula) == {}


def test_simplify_expr_with_partition_formula_substitutes_and_folds():
    expr = Op(
        "and!",
        (
            Op("eq!", (Var("INST"), Const(26))),
            Op("==>", (Op("eq!", (Var("INST"), Const(26))), Op("eq!", (Var("OUT"), Var("ARG"))))),
            Op(">=", (Op("+", (Var("ARG"), Const(2))), Const(5))),
        ),
    )

    simplified = simplify_expr_with_partition_formula(expr, and_(atom("INST", 26), atom("ARG", 3)))

    assert simplified == Op("eq!", (Var("OUT"), Const(3)))


def test_simplify_expr_with_partition_formula_preserves_uncertain_guards():
    expr = Op("==>", (Op("eq!", (Var("INST"), Const(27))), Op("eq!", (Var("OUT"), Var("ARG")))))

    simplified = simplify_expr_with_partition_formula(expr, and_(atom("INST", 26), atom("ARG", 3)))

    assert simplified == Const(True)
