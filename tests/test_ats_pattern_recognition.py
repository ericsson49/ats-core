from unittest import TestCase

from ats.analysis import BoolAffineAtom, ByteDecompAtom, DivModAtom, recognize_constraint_patterns, recognize_module_patterns
from ats.ir import (
    AtsModule,
    Column,
    ConstraintDomain,
    Const,
    Op,
    RangeConstraint,
    RowConstraint,
    Var,
)


class AtsPatternRecognitionTest(TestCase):
    def test_recognize_divmod(self):
        module = AtsModule(
            name="demo",
            columns=(
                Column("a"),
                Column("q"),
                Column("r", ranges=(RangeConstraint(0, 256),)),
            ),
            constraints=(
                RowConstraint(
                    name="divmod",
                    body=Op("eq!", (Var("a"), Op("+", (Op("*", (Const(256), Var("q"))), Var("r"))))),
                ),
            ),
        )

        atoms = recognize_module_patterns(module)
        self.assertEqual((DivModAtom(x=Var("a"), quotient=Var("q"), remainder=Var("r"), radix=256, source_constraint="divmod"),), atoms)

    def test_recognize_byte_decomp(self):
        module = AtsModule(
            name="demo",
            columns=(
                Column("x"),
                Column("b0", ranges=(RangeConstraint(0, 256),)),
                Column("b1", ranges=(RangeConstraint(0, 256),)),
                Column("b2", ranges=(RangeConstraint(0, 256),)),
            ),
            constraints=(
                RowConstraint(
                    name="bytes",
                    body=Op(
                        "eq!",
                        (
                            Var("x"),
                            Op(
                                "+",
                                (
                                    Var("b0"),
                                    Op("*", (Const(256), Var("b1"))),
                                    Op("*", (Const(256**2), Var("b2"))),
                                ),
                            ),
                        ),
                    ),
                ),
            ),
        )

        atoms = recognize_module_patterns(module)
        self.assertEqual((ByteDecompAtom(x=Var("x"), bytes=(Var("b0"), Var("b1"), Var("b2")), source_constraint="bytes"),), atoms)

    def test_recognize_bool_affine(self):
        module = AtsModule(
            name="demo",
            columns=(
                Column("flag", ranges=(RangeConstraint(0, 2),)),
                Column("out"),
                Column("x"),
                Column("y"),
            ),
            constraints=(
                RowConstraint(
                    name="select",
                    body=Op(
                        "eq!",
                        (
                            Var("out"),
                            Op("+", (Var("x"), Op("*", (Var("flag"), Op("-", (Var("y"), Var("x"))))))),
                        ),
                    ),
                ),
            ),
        )

        atoms = recognize_module_patterns(module)
        self.assertEqual(
            (BoolAffineAtom(flag=Var("flag"), when_false=Var("x"), when_true=Var("y"), output=Var("out"), source_constraint="select"),),
            atoms,
        )

    def test_constraint_level_recognition(self):
        module = AtsModule(
            name="demo",
            columns=(Column("flag", ranges=(RangeConstraint(0, 2),)), Column("out"), Column("x"), Column("y")),
        )
        constraint = RowConstraint(
            name="select",
            domain=ConstraintDomain.ALL_ROWS,
            body=Op(
                "eq!",
                (
                    Var("out"),
                    Op("+", (Var("x"), Op("*", (Var("flag"), Op("-", (Var("y"), Var("x"))))))),
                ),
            ),
        )
        atoms = recognize_constraint_patterns(constraint, module)
        self.assertEqual(
            (BoolAffineAtom(flag=Var("flag"), when_false=Var("x"), when_true=Var("y"), output=Var("out"), source_constraint="select"),),
            atoms,
        )
