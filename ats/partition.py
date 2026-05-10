"""Small predicate-partition layer for ATS validation.

Partitions are boolean formulas over equality atoms of the form
``column = constant``. The intended normalization sweet spot is a disjunction
of cubes, where each cube is a conjunction of positive equality atoms. These
cubes are cheap for solver simplifiers to consume and are a good common
substrate for case splits, heartbeat/frame predicates, and future partitioning
heuristics. Formulas that are not positive cube-DNF friendly are still kept as
ordinary ATS predicates.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from ats.ir import Const, Expr, Op, Var


@dataclass(eq=True, frozen=True, order=True)
class EqAtom:
    var: str
    value: int | bool

    def to_expr(self) -> Expr:
        return Op("eq!", (Var(self.var), Const(self.value)))


@dataclass(eq=True, frozen=True)
class FormulaConst:
    value: bool

    def to_expr(self) -> Expr:
        return Const(self.value)


@dataclass(eq=True, frozen=True)
class FormulaAtom:
    atom: EqAtom

    def to_expr(self) -> Expr:
        return self.atom.to_expr()


@dataclass(eq=True, frozen=True)
class FormulaNot:
    formula: "PartitionFormula"

    def to_expr(self) -> Expr:
        return Op("not!", (formula_to_expr(self.formula),))


@dataclass(eq=True, frozen=True)
class FormulaAnd:
    args: tuple["PartitionFormula", ...]

    def to_expr(self) -> Expr:
        if not self.args:
            return Const(True)
        if len(self.args) == 1:
            return formula_to_expr(self.args[0])
        dnf = formula_to_dnf(self)
        if dnf is not None:
            return dnf.to_expr()
        return Op("and!", tuple(formula_to_expr(arg) for arg in self.args))


@dataclass(eq=True, frozen=True)
class FormulaOr:
    args: tuple["PartitionFormula", ...]

    def to_expr(self) -> Expr:
        if not self.args:
            return Const(False)
        if len(self.args) == 1:
            return formula_to_expr(self.args[0])
        dnf = formula_to_dnf(self)
        if dnf is not None:
            return dnf.to_expr()
        return Op("or!", tuple(formula_to_expr(arg) for arg in self.args))


PartitionFormula = FormulaConst | FormulaAtom | FormulaNot | FormulaAnd | FormulaOr


@dataclass(eq=True, frozen=True)
class Cube:
    atoms: tuple[EqAtom, ...] = ()

    def __post_init__(self) -> None:
        values: dict[str, int | bool] = {}
        for atom in self.atoms:
            if atom.var in values and values[atom.var] != atom.value:
                raise ValueError(f"conflicting cube assignments for {atom.var!r}")
            values[atom.var] = atom.value
        object.__setattr__(self, "atoms", tuple(sorted(EqAtom(var, value) for var, value in values.items())))

    def combine(self, other: "Cube") -> "Cube | None":
        try:
            return Cube((*self.atoms, *other.atoms))
        except ValueError:
            return None

    def to_expr(self) -> Expr:
        if not self.atoms:
            return Const(True)
        if len(self.atoms) == 1:
            return self.atoms[0].to_expr()
        return Op("and!", tuple(atom.to_expr() for atom in self.atoms))


@dataclass(eq=True, frozen=True)
class Dnf:
    cubes: tuple[Cube, ...]

    @classmethod
    def true(cls) -> "Dnf":
        return cls((Cube(),))

    @classmethod
    def false(cls) -> "Dnf":
        return cls(())

    @classmethod
    def atom(cls, atom: EqAtom) -> "Dnf":
        return cls((Cube((atom,)),))

    def and_(self, other: "Dnf") -> "Dnf":
        cubes = []
        for left in self.cubes:
            for right in other.cubes:
                combined = left.combine(right)
                if combined is not None:
                    cubes.append(combined)
        return Dnf(tuple(dict.fromkeys(cubes)))

    def or_(self, other: "Dnf") -> "Dnf":
        return Dnf(tuple(dict.fromkeys((*self.cubes, *other.cubes))))

    def to_expr(self) -> Expr:
        if not self.cubes:
            return Const(False)
        if len(self.cubes) == 1:
            return self.cubes[0].to_expr()
        return Op("or!", tuple(cube.to_expr() for cube in self.cubes))


def eq_atom(var: str, value: int | bool) -> EqAtom:
    return EqAtom(var, value)


def atom(var: str, value: int | bool) -> FormulaAtom:
    return FormulaAtom(EqAtom(var, value))


def true() -> FormulaConst:
    return FormulaConst(True)


def false() -> FormulaConst:
    return FormulaConst(False)


def not_(formula: PartitionFormula) -> PartitionFormula:
    match formula:
        case FormulaConst(value):
            return FormulaConst(not value)
        case FormulaNot(inner):
            return inner
        case _:
            return FormulaNot(formula)


def and_(*args: PartitionFormula) -> PartitionFormula:
    flat: list[PartitionFormula] = []
    for arg in args:
        match arg:
            case FormulaConst(True):
                continue
            case FormulaConst(False):
                return FormulaConst(False)
            case FormulaAnd(children):
                flat.extend(children)
            case _:
                flat.append(arg)
    if not flat:
        return FormulaConst(True)
    if len(flat) == 1:
        return flat[0]
    return FormulaAnd(tuple(flat))


def or_(*args: PartitionFormula) -> PartitionFormula:
    flat: list[PartitionFormula] = []
    for arg in args:
        match arg:
            case FormulaConst(False):
                continue
            case FormulaConst(True):
                return FormulaConst(True)
            case FormulaOr(children):
                flat.extend(children)
            case _:
                flat.append(arg)
    if not flat:
        return FormulaConst(False)
    if len(flat) == 1:
        return flat[0]
    return FormulaOr(tuple(flat))


def formula_to_expr(formula: PartitionFormula) -> Expr:
    return formula.to_expr()


def formula_to_dnf(formula: PartitionFormula) -> Dnf | None:
    match formula:
        case FormulaConst(True):
            return Dnf.true()
        case FormulaConst(False):
            return Dnf.false()
        case FormulaAtom(atom):
            return Dnf.atom(atom)
        case FormulaAnd(args):
            result = Dnf.true()
            for arg in args:
                arg_dnf = formula_to_dnf(arg)
                if arg_dnf is None:
                    return None
                result = result.and_(arg_dnf)
            return result
        case FormulaOr(args):
            result = Dnf.false()
            for arg in args:
                arg_dnf = formula_to_dnf(arg)
                if arg_dnf is None:
                    return None
                result = result.or_(arg_dnf)
            return result
        case FormulaNot():
            return None


def cube_expr(assignments: dict[str, int | bool] | Iterable[EqAtom]) -> Expr:
    if isinstance(assignments, dict):
        return Cube(tuple(EqAtom(var, value) for var, value in assignments.items())).to_expr()
    return Cube(tuple(assignments)).to_expr()


def expr_to_dnf(expr: Expr) -> Dnf | None:
    match expr:
        case Const(True):
            return Dnf.true()
        case Const(False):
            return Dnf.false()
        case Op(("eq!" | "=" | "=="), (Var(name), Const(value))):
            return Dnf.atom(EqAtom(name, value))
        case Op(("eq!" | "=" | "=="), (Const(value), Var(name))):
            return Dnf.atom(EqAtom(name, value))
        case Op("and!", args):
            result = Dnf.true()
            for arg in args:
                arg_dnf = expr_to_dnf(arg)
                if arg_dnf is None:
                    return None
                result = result.and_(arg_dnf)
            return result
        case Op("or!", args):
            result = Dnf.false()
            for arg in args:
                arg_dnf = expr_to_dnf(arg)
                if arg_dnf is None:
                    return None
                result = result.or_(arg_dnf)
            return result
        case _:
            return None


def expr_to_formula(expr: Expr) -> PartitionFormula | None:
    match expr:
        case Const(value) if isinstance(value, bool):
            return FormulaConst(value)
        case Op(("eq!" | "=" | "=="), (Var(name), Const(value))):
            return FormulaAtom(EqAtom(name, value))
        case Op(("eq!" | "=" | "=="), (Const(value), Var(name))):
            return FormulaAtom(EqAtom(name, value))
        case Op("not!", (arg,)):
            arg_formula = expr_to_formula(arg)
            return None if arg_formula is None else not_(arg_formula)
        case Op("and!", args):
            formulas = tuple(expr_to_formula(arg) for arg in args)
            if any(formula is None for formula in formulas):
                return None
            return and_(*formulas)
        case Op("or!", args):
            formulas = tuple(expr_to_formula(arg) for arg in args)
            if any(formula is None for formula in formulas):
                return None
            return or_(*formulas)
        case _:
            return None


def conditions_to_dnf(conditions: Iterable[Expr]) -> Dnf | None:
    result = Dnf.true()
    for condition in conditions:
        condition_dnf = expr_to_dnf(condition)
        if condition_dnf is None:
            return None
        result = result.and_(condition_dnf)
    return result


def conditions_to_expr(conditions: Iterable[Expr]) -> Expr | None:
    conditions = tuple(conditions)
    if not conditions:
        return None
    dnf = conditions_to_dnf(conditions)
    if dnf is not None:
        return dnf.to_expr()
    if len(conditions) == 1:
        return conditions[0]
    return Op("and!", conditions)


def value_partition(column: str, values: Iterable[int], *, name_prefix: str | None = None) -> tuple[tuple[str, Expr], ...]:
    prefix = name_prefix or column.lower()
    return tuple((f"{prefix}_{value}", EqAtom(column, value).to_expr()) for value in values)


__all__ = [
    "Cube",
    "Dnf",
    "EqAtom",
    "FormulaAnd",
    "FormulaAtom",
    "FormulaConst",
    "FormulaNot",
    "FormulaOr",
    "PartitionFormula",
    "and_",
    "atom",
    "conditions_to_dnf",
    "conditions_to_expr",
    "cube_expr",
    "eq_atom",
    "expr_to_formula",
    "expr_to_dnf",
    "false",
    "formula_to_dnf",
    "formula_to_expr",
    "not_",
    "or_",
    "true",
    "value_partition",
]
