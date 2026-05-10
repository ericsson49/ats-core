from ats.ir import AtsModule, Binding, Column, ColumnAnnotation, Const, ConstraintDomain, Let, Op, RangeConstraint, RowConstraint, Shift, Var
from ats.scheme import Env, module_to_scheme, parse_expr, parse_module, parse_program


def test_parse_expr_maps_scheme_ops_to_ats_ops():
    assert parse_expr("(=> (!= DIVISOR 0) (= REMAINDER (mod DIVIDEND DIVISOR)))") == Op(
        "==>",
        (
            Op("neq!", (Var("DIVISOR"), Const(0))),
            Op("eq!", (Var("REMAINDER"), Op("%", (Var("DIVIDEND"), Var("DIVISOR"))))),
        ),
    )


def test_parse_expr_supports_let_if_and_shift():
    assert parse_expr("(let ((x (+ A 1))) (if (= x 0) (= B (shift C -1)) (= B x)))") == Let(
        (Binding("x", Op("+", (Var("A"), Const(1)))),),
        Op(
            "ite!",
            (
                Op("eq!", (Var("x"), Const(0))),
                Op("eq!", (Var("B"), Shift(Var("C"), -1))),
                Op("eq!", (Var("B"), Var("x"))),
            ),
        ),
    )


def test_parse_expr_uses_parallel_let_bindings():
    env = Env.empty().with_constant("x", Const(9))

    assert parse_expr("(let ((x 1) (y x)) (= y 9))", env) == Let(
        (
            Binding("x", Const(1)),
            Binding("y", Const(9)),
        ),
        Op("eq!", (Var("y"), Const(9))),
    )


def test_parse_program_expands_constants_functions_and_finite_for():
    _, specs, _ = parse_program(
        """
        (defconst THETA 256)
        (defn byte-term (x k) (* (select-byte x k) (^ THETA k)))
        (defspec decomp
          (= A (for + ((k 0 2)) (byte-term A k))))
        """
    )

    assert specs["decomp"] == Op(
        "eq!",
        (
            Var("A"),
            Op(
                "+",
                (
                    Op("*", (Op("select-byte", (Var("A"), Const(0))), Const(1))),
                    Op("*", (Op("select-byte", (Var("A"), Const(1))), Const(256))),
                    Op("*", (Op("select-byte", (Var("A"), Const(2))), Const(65536))),
                ),
            ),
        ),
    )


def test_parse_module_supports_columns_and_constraints():
    module = parse_module(
        """
        (module toy
          (columns
            (STAMP (range 0 none))
            (CT :byte (range 0 16)))
          (constraint frame-start
            (domain first_row)
            (= CT 0))
          (constraint guarded
            (guard (!= STAMP 0))
            (= CT 1)))
        """
    )

    assert module == AtsModule(
        name="toy",
        columns=(
            Column("STAMP", ranges=(RangeConstraint(0, None),)),
            Column("CT", annotation=ColumnAnnotation(":byte"), ranges=(RangeConstraint(0, 16),)),
        ),
        constraints=(
            RowConstraint(Op("eq!", (Var("CT"), Const(0))), domain=ConstraintDomain.FIRST_ROW, name="frame-start"),
            RowConstraint(Op("eq!", (Var("CT"), Const(1))), guard=Op("neq!", (Var("STAMP"), Const(0))), name="guarded"),
        ),
    )


def test_module_to_scheme_round_trips_through_parser():
    module = AtsModule(
        name="toy",
        columns=(
            Column("STAMP", ranges=(RangeConstraint(0, None),)),
            Column("CT", annotation=ColumnAnnotation(":byte"), ranges=(RangeConstraint(0, 16),)),
        ),
        constraints=(
            RowConstraint(Op("eq!", (Var("CT"), Const(0))), domain=ConstraintDomain.FIRST_ROW, name="frame-start"),
            RowConstraint(Op("eq!", (Var("CT"), Const(1))), guard=Op("neq!", (Var("STAMP"), Const(0))), name="guarded"),
        ),
    )

    assert parse_module(module_to_scheme(module)) == module
