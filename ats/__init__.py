"""Generic Arithmetized Transition System infrastructure.

This package is intended to host frontend-independent IR, analysis, and
backend components for trace-based constraint systems.
"""

from . import analysis, backend, ir, partition, scheme

__all__ = [
    "analysis",
    "backend",
    "ir",
    "partition",
    "scheme",
]
