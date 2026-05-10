from unittest import TestCase

import z3

from ats.backend import column_range_constraints_to_z3, constraint_to_z3, expr_to_z3, module_row_constraints_to_z3
from ats.ir import AtsModule, Column, Const, ConstraintDomain, Let, Binding, Op, RangeConstraint, RowConstraint, Shift, Var


class AtsZ3BackendTest(TestCase):
    def compare(self, a, b):
        s = z3.Solver()
        s.add(a != b)
        self.assertEqual(z3.unsat, s.check(), f"{a} != {b}")

    def test_expr_to_z3(self):
        a_0, a_1, b_0 = z3.Ints("a_0 a_1 b_0")

        expr = Op("eq!", (Op("+", (Shift(Var("a"), 1), Const(1))), Var("b")))
        self.compare(a_1 + 1 == b_0, expr_to_z3(expr, row=0))

        let_expr = Let(
            bindings=(Binding("tmp0", Op("+", (Var("a"), Const(1)))),),
            body=Op("eq!", (Var("tmp0"), Var("b"))),
        )
        self.compare(a_0 + 1 == b_0, expr_to_z3(let_expr, row=0))

    def test_desugaring_and_logical_ops(self):
        a_0, b_0 = z3.Ints("a_0 b_0")

        self.compare(z3.Implies(a_0 == 0, b_0 == 1), expr_to_z3(Op("if-zero", (Var("a"), Op("eq!", (Var("b"), Const(1))))), row=0))
        self.compare(z3.If(a_0 != 0, z3.IntVal(1), z3.IntVal(0)) == 1, expr_to_z3(Op("eq!", (Op("~", (Var("a"),)), Const(1))), row=0))

    def test_constraint_to_z3(self):
        a_0, b_0, guard_0 = z3.Ints("a_0 b_0 guard_0")
        constraint = RowConstraint(
            body=Op("eq!", (Var("a"), Var("b"))),
            guard=Op("neq!", (Var("guard"), Const(0))),
        )

        self.compare(z3.Implies(guard_0 != 0, a_0 == b_0), constraint_to_z3(constraint, row=0))

    def test_constraint_domains(self):
        first = RowConstraint(body=Op("eq!", (Var("a"), Const(0))), domain=ConstraintDomain.FIRST_ROW)
        last = RowConstraint(body=Op("eq!", (Var("a"), Const(1))), domain=ConstraintDomain.LAST_ROW)

        self.assertIsNone(constraint_to_z3(first, row=1))
        self.assertIsNone(constraint_to_z3(last, row=0, n_rows=2))
        self.assertIsNotNone(constraint_to_z3(first, row=0))
        self.assertIsNotNone(constraint_to_z3(last, row=1, n_rows=2))

    def test_column_and_module_row_constraints(self):
        a_0, b_0 = z3.Ints("a_0 b_0")
        column = Column("a", ranges=(RangeConstraint(0, 256),))
        self.assertEqual(2, len(column_range_constraints_to_z3(column, row=0)))

        module = AtsModule(
            name="demo",
            columns=(column, Column("b")),
            constraints=(RowConstraint(body=Op("eq!", (Var("a"), Var("b")))),),
        )
        constraints = module_row_constraints_to_z3(module, row=0, n_rows=1)

        self.assertEqual(3, len(constraints))
        self.compare(z3.And(*constraints), z3.And(a_0 >= 0, a_0 < 256, a_0 == b_0))
