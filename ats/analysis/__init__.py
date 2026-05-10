"""Pattern recognition and other ATS-level analyses."""

from .atoms import Atom, BoolAffineAtom, ByteDecompAtom, DivModAtom
from .patterns import recognize_constraint_patterns, recognize_module_patterns
from .correctness import (
    CorrectnessCheckResult,
    CorrectnessCounterexample,
    check_correctness,
    dump_model,
)
from .cube_simplifier import (
    cube_substitutions,
    partition_formula_cube,
    partition_formula_substitutions,
    simplify_expr_with_cube,
    simplify_expr_with_partition_formula,
    simplify_expr_with_substitutions,
)
from .testgen import (
    build_test_constraints,
    check_test_vector,
    generate_tests,
    mk_test_generator,
    mk_trace_shape,
    preprocess_constraints,
    select_literals,
    trace_shape_generator,
    trace_blocking_clause,
    trace_to_json,
)
from .uniqueness import (
    FunctionalDependency,
    UniquenessCheckResult,
    UniquenessCounterexample,
    check_uniqueness,
    default_frame_start,
    default_frame_stop,
    dump_two_trace_model,
    functional_dependency,
)

__all__ = [
    "Atom",
    "BoolAffineAtom",
    "ByteDecompAtom",
    "CorrectnessCheckResult",
    "CorrectnessCounterexample",
    "DivModAtom",
    "FunctionalDependency",
    "UniquenessCheckResult",
    "UniquenessCounterexample",
    "build_test_constraints",
    "check_correctness",
    "check_uniqueness",
    "check_test_vector",
    "cube_substitutions",
    "default_frame_start",
    "default_frame_stop",
    "dump_model",
    "dump_two_trace_model",
    "functional_dependency",
    "generate_tests",
    "mk_test_generator",
    "mk_trace_shape",
    "partition_formula_cube",
    "partition_formula_substitutions",
    "preprocess_constraints",
    "recognize_constraint_patterns",
    "recognize_module_patterns",
    "select_literals",
    "simplify_expr_with_cube",
    "simplify_expr_with_partition_formula",
    "simplify_expr_with_substitutions",
    "trace_shape_generator",
    "trace_blocking_clause",
    "trace_to_json",
]
