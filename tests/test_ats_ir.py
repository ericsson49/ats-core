from unittest import TestCase

from ats.ir import (
    AtsModule,
    Binding,
    Column,
    ColumnAnnotation,
    ConstraintDomain,
    Const,
    Let,
    Op,
    RangeConstraint,
    RowConstraint,
    Shift,
    Var,
    module_from_json,
    module_to_json,
    pretty_expr,
    pretty_module,
)


class AtsIrTest(TestCase):
    def test_pretty_expr(self):
        expr = Let(
            bindings=(Binding("tmp0", Op("+", (Var("a"), Const(1)))),),
            body=Op("eq!", (Var("tmp0"), Var("b"))),
        )
        self.assertEqual("(let ((tmp0 (+ a 1))) (eq! tmp0 b))", pretty_expr(expr))
        self.assertEqual("(shift a 1)", pretty_expr(Shift(Var("a"), 1)))

    def test_basic_module_shape(self):
        expr = Let(
            bindings=(Binding("tmp0", Op("+", (Var("a"), Const(1)))),),
            body=Op("eq!", (Var("tmp0"), Var("b"))),
        )
        constr = RowConstraint(
            name="demo",
            body=expr,
            domain=ConstraintDomain.FIRST_ROW,
            guard=Op("neq!", (Var("STAMP"), Const(0))),
        )
        mod = AtsModule(
            name="demo_mod",
            columns=(
                Column("a", annotation=ColumnAnnotation("Int"), ranges=(RangeConstraint(0, 256),)),
                Column("b"),
            ),
            constraints=(constr,),
            metadata={"source": "test"},
        )

        self.assertEqual("demo_mod", mod.name)
        self.assertEqual("a", mod.columns[0].name)
        self.assertEqual(256, mod.columns[0].ranges[0].upper_exclusive)
        self.assertEqual(ConstraintDomain.FIRST_ROW, mod.constraints[0].domain)

    def test_pretty_module(self):
        expr = Let(
            bindings=(Binding("tmp0", Op("+", (Var("a"), Const(1)))),),
            body=Op("eq!", (Var("tmp0"), Var("b"))),
        )
        mod = AtsModule(
            name="demo_mod",
            columns=(
                Column("a", annotation=ColumnAnnotation("Int"), ranges=(RangeConstraint(0, 256),)),
                Column("b"),
            ),
            constraints=(
                RowConstraint(
                    name="demo",
                    body=expr,
                    domain=ConstraintDomain.FIRST_ROW,
                    guard=Op("neq!", (Var("STAMP"), Const(0))),
                ),
            ),
            metadata={"source": "test"},
        )

        expected = """(module demo_mod
  (metadata
    (source "test")
  )
  (columns
    (a (annotation Int) (range 0 256))
    (b)
  )
  (constraints
    (constraint demo
      (domain first_row)
      (guard (neq! STAMP 0))
      (let ((tmp0 (+ a 1))) (eq! tmp0 b))
    )
  )
)"""
        self.assertEqual(expected, pretty_module(mod))

    def test_module_json_roundtrip(self):
        expr = Let(
            bindings=(Binding("tmp0", Op("+", (Shift(Var("a"), 1), Const(1)))),),
            body=Op("and!", (Op("eq!", (Var("tmp0"), Var("b"))), Const(True))),
        )
        mod = AtsModule(
            name="demo_mod",
            columns=(
                Column("a", annotation=ColumnAnnotation(":i16"), ranges=(RangeConstraint(0, 256),)),
                Column("b", ranges=(RangeConstraint(None, None),)),
            ),
            constraints=(
                RowConstraint(
                    name="demo",
                    body=expr,
                    domain=ConstraintDomain.LAST_ROW,
                    guard=Op("neq!", (Var("STAMP"), Const(0))),
                ),
            ),
            metadata={"source": "test"},
        )

        rendered = module_to_json(mod)

        self.assertIn('"format": "ats-ir"', rendered)
        self.assertEqual(mod, module_from_json(rendered))
