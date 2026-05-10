"""Pattern recognition and other ATS-level analyses."""

from .atoms import Atom, BoolAffineAtom, ByteDecompAtom, DivModAtom
from .bmc import BoundedCheckResult, BoundedCounterexample, bounded_model_check
from .induction import InductionDirection, InductiveCounterexample, InductiveProofResult, check_inductive, prove_inductive
from .patterns import recognize_constraint_patterns, recognize_module_patterns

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
    "prove_inductive",
    "recognize_constraint_patterns",
    "recognize_module_patterns",
]
