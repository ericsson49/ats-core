"""Guarded simplification from positive equality cubes."""

from __future__ import annotations

from collections.abc import Mapping

from ats.ir import Binding, Const, Expr, Let, Op, Shift, Var
from ats.partition import Cube, EqAtom, PartitionFormula, formula_to_dnf


def cube_substitutions(cube: Cube) -> dict[str, Const]:
    return {atom.var: Const(atom.value) for atom in cube.atoms}


def partition_formula_cube(formula: PartitionFormula) -> Cube | None:
    dnf = formula_to_dnf(formula)
    if dnf is None or len(dnf.cubes) != 1:
        return None
    return dnf.cubes[0]


def partition_formula_substitutions(formula: PartitionFormula) -> dict[str, Const]:
    cube = partition_formula_cube(formula)
    return {} if cube is None else cube_substitutions(cube)


def simplify_expr_with_substitutions(expr: Expr, substitutions: Mapping[str, Const]) -> Expr:
    if not substitutions:
        return expr
    match expr:
        case Var(name) if name in substitutions:
            return substitutions[name]
        case Var() | Const():
            return expr
        case Shift():
            return expr
        case Let(bindings, body):
            simplified_bindings = tuple(
                Binding(binding.name, simplify_expr_with_substitutions(binding.value, substitutions))
                for binding in bindings
            )
            local_substitutions = dict(substitutions)
            for binding in simplified_bindings:
                local_substitutions.pop(binding.name, None)
            return simplify_expr_with_substitutions(body, local_substitutions)
        case Op(name, args):
            return _simplify_op(name, tuple(simplify_expr_with_substitutions(arg, substitutions) for arg in args))
        case _:
            raise TypeError(f"unsupported ATS expression: {expr!r}")


def simplify_expr_with_cube(expr: Expr, cube: Cube) -> Expr:
    return simplify_expr_with_substitutions(expr, cube_substitutions(cube))


def simplify_expr_with_partition_formula(expr: Expr, formula: PartitionFormula) -> Expr:
    return simplify_expr_with_substitutions(expr, partition_formula_substitutions(formula))


def _truth_value(expr: Expr) -> bool | None:
    return expr.value if isinstance(expr, Const) and isinstance(expr.value, bool) else None


def _int_value(expr: Expr) -> int | None:
    return expr.value if isinstance(expr, Const) and isinstance(expr.value, int) and not isinstance(expr.value, bool) else None


def _bool_const(value: bool) -> Const:
    return Const(value)


def _int_const(value: int) -> Const:
    return Const(value)


def _as_bool_static(expr: Expr) -> bool | None:
    truth = _truth_value(expr)
    if truth is not None:
        return truth
    value = _int_value(expr)
    if value is not None:
        return value != 0
    return None


def _simplify_op(name: str, args: tuple[Expr, ...]) -> Expr:
    match name, args:
        case "eq!", (a, b):
            if a == b:
                return _bool_const(True)
            a_int, b_int = _int_value(a), _int_value(b)
            if a_int is not None and b_int is not None:
                return _bool_const(a_int == b_int)
            a_bool, b_bool = _truth_value(a), _truth_value(b)
            if a_bool is not None and b_bool is not None:
                return _bool_const(a_bool == b_bool)
            return Op(name, args)
        case "neq!", (a, b):
            equal = _simplify_op("eq!", (a, b))
            if isinstance(equal, Const) and isinstance(equal.value, bool):
                return _bool_const(not equal.value)
            return Op(name, args)
        case (">" | ">=" | "<" | "<="), (a, b):
            a_int, b_int = _int_value(a), _int_value(b)
            if a_int is not None and b_int is not None:
                return _bool_const({
                    ">": a_int > b_int,
                    ">=": a_int >= b_int,
                    "<": a_int < b_int,
                    "<=": a_int <= b_int,
                }[name])
            return Op(name, args)
        case "and!", _:
            simplified = []
            for arg in args:
                truth = _as_bool_static(arg)
                if truth is False:
                    return _bool_const(False)
                if truth is True:
                    continue
                simplified.append(arg)
            if not simplified:
                return _bool_const(True)
            if len(simplified) == 1:
                return simplified[0]
            return Op(name, tuple(simplified))
        case "or!", _:
            simplified = []
            for arg in args:
                truth = _as_bool_static(arg)
                if truth is True:
                    return _bool_const(True)
                if truth is False:
                    continue
                simplified.append(arg)
            if not simplified:
                return _bool_const(False)
            if len(simplified) == 1:
                return simplified[0]
            return Op(name, tuple(simplified))
        case "not!", (a,):
            truth = _as_bool_static(a)
            return _bool_const(not truth) if truth is not None else Op(name, args)
        case "==>", (a, b):
            premise = _as_bool_static(a)
            conclusion = _as_bool_static(b)
            if premise is False:
                return _bool_const(True)
            if premise is True:
                return b
            if conclusion is True:
                return _bool_const(True)
            if conclusion is False:
                return Op("not!", (a,))
            return Op(name, args)
        case "ite!", (a, b, c):
            condition = _as_bool_static(a)
            if condition is True:
                return b
            if condition is False:
                return c
            if b == c:
                return b
            return Op(name, args)
        case "+", _:
            values = [_int_value(arg) for arg in args]
            if all(value is not None for value in values):
                return _int_const(sum(value for value in values if value is not None))
            return Op(name, args)
        case "-", (a,):
            value = _int_value(a)
            return _int_const(-value) if value is not None else Op(name, args)
        case "-", (a, *rest):
            values = [_int_value(arg) for arg in args]
            if all(value is not None for value in values):
                head, *tail = values
                assert head is not None
                return _int_const(head - sum(value for value in tail if value is not None))
            return Op(name, args)
        case "*", _:
            values = [_int_value(arg) for arg in args]
            if all(value is not None for value in values):
                result = 1
                for value in values:
                    assert value is not None
                    result *= value
                return _int_const(result)
            return Op(name, args)
        case "/", (a, b):
            a_int, b_int = _int_value(a), _int_value(b)
            if a_int is not None and b_int not in (None, 0):
                return _int_const(a_int // b_int)
            return Op(name, args)
        case "%", (a, b):
            a_int, b_int = _int_value(a), _int_value(b)
            if a_int is not None and b_int not in (None, 0):
                return _int_const(a_int % b_int)
            return Op(name, args)
        case "~", (a,):
            truth = _as_bool_static(a)
            return _int_const(1 if truth else 0) if truth is not None else Op(name, args)
        case _:
            return Op(name, args)


__all__ = [
    "cube_substitutions",
    "partition_formula_cube",
    "partition_formula_substitutions",
    "simplify_expr_with_cube",
    "simplify_expr_with_partition_formula",
    "simplify_expr_with_substitutions",
]
