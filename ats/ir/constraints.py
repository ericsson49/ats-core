"""Constraint IR for Arithmetized Transition Systems."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .expr import Expr


class ConstraintDomain(Enum):
    ALL_ROWS = "all_rows"
    FIRST_ROW = "first_row"
    LAST_ROW = "last_row"


@dataclass(eq=True, frozen=True)
class RowConstraint:
    body: Expr
    domain: ConstraintDomain = ConstraintDomain.ALL_ROWS
    guard: Expr | None = None
    name: str | None = None


@dataclass(eq=True, frozen=True)
class LookupConstraint:
    name: str | None = None


@dataclass(eq=True, frozen=True)
class PermutationConstraint:
    name: str | None = None


Constraint = RowConstraint | LookupConstraint | PermutationConstraint

