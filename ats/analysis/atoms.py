"""Semantic atoms recognized from ATS constraints."""

from __future__ import annotations

from dataclasses import dataclass

from ats.ir import Expr, Var


@dataclass(eq=True, frozen=True)
class DivModAtom:
    x: Var
    quotient: Var
    remainder: Var
    radix: int
    source_constraint: str | None = None


@dataclass(eq=True, frozen=True)
class ByteDecompAtom:
    x: Var
    bytes: tuple[Var, ...]
    radix: int = 256
    source_constraint: str | None = None


@dataclass(eq=True, frozen=True)
class BoolAffineAtom:
    flag: Var
    when_false: Expr
    when_true: Expr
    output: Var
    source_constraint: str | None = None


Atom = DivModAtom | ByteDecompAtom | BoolAffineAtom
