"""Pattern recognition and other ATS-level analyses."""

from .atoms import Atom, BoolAffineAtom, ByteDecompAtom, DivModAtom
from .bmc import BoundedCheckResult, BoundedCounterexample, bounded_model_check
from .induction import InductionDirection, InductiveCounterexample, InductiveProofResult, check_inductive, prove_inductive
from .patterns import recognize_constraint_patterns, recognize_module_patterns
from .cube_simplifier import (
    cube_substitutions,
    partition_formula_cube,
    partition_formula_substitutions,
    simplify_expr_with_cube,
    simplify_expr_with_partition_formula,
    simplify_expr_with_substitutions,
)

__all__ = [
    "Atom",
    "BoolAffineAtom",
    "BoundedCheckResult",
    "BoundedCounterexample",
    "ByteDecompAtom",
    "DivModAtom",
    "InductionDirection",
    "InductiveCounterexample",
    "InductiveProofResult",
    "bounded_model_check",
    "check_inductive",
    "cube_substitutions",
    "partition_formula_cube",
    "partition_formula_substitutions",
    "prove_inductive",
    "recognize_constraint_patterns",
    "recognize_module_patterns",
    "simplify_expr_with_cube",
    "simplify_expr_with_partition_formula",
    "simplify_expr_with_substitutions",
]
