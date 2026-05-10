"""Core expression IR for Arithmetized Transition Systems."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeAlias


@dataclass(eq=True, frozen=True)
class Var:
    name: str


@dataclass(eq=True, frozen=True)
class Const:
    value: int | str | bool


@dataclass(eq=True, frozen=True)
class Binding:
    name: str
    value: "Expr"


@dataclass(eq=True, frozen=True)
class Let:
    bindings: tuple[Binding, ...]
    body: "Expr"


@dataclass(eq=True, frozen=True)
class Shift:
    base: Var
    offset: int


@dataclass(eq=True, frozen=True)
class Op:
    name: str
    args: tuple["Expr", ...]


Expr: TypeAlias = Var | Const | Let | Shift | Op
