"""Module-level IR for Arithmetized Transition Systems."""

from __future__ import annotations

from dataclasses import dataclass, field

from .constraints import Constraint


@dataclass(eq=True, frozen=True)
class ColumnAnnotation:
    name: str


@dataclass(eq=True, frozen=True)
class RangeConstraint:
    lower: int | None = 0
    upper_exclusive: int | None = None


@dataclass(eq=True, frozen=True)
class Column:
    name: str
    annotation: ColumnAnnotation | None = None
    ranges: tuple[RangeConstraint, ...] = ()


@dataclass(eq=True, frozen=True)
class AtsModule:
    name: str
    columns: tuple[Column, ...] = ()
    constraints: tuple[Constraint, ...] = ()
    metadata: dict[str, str] = field(default_factory=dict)

