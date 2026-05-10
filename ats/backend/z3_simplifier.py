"""Formula simplification helpers for Z3-backed ATS analyses."""

from __future__ import annotations

from collections.abc import Iterable

import z3

_propagate_values_t = z3.Tactic("propagate-values")
_propagate_values2_t = z3.Tactic("propagate-values2")
_prop_values_t = z3.Repeat(z3.Then(_propagate_values_t, _propagate_values2_t))


def _apply_tac(tactic, goal: z3.Goal) -> z3.Goal:
    result = tactic(goal)
    assert len(result) == 1
    return result[0]


def _is_var(expr) -> bool:
    return z3.is_const(expr) and not z3.is_int_value(expr) and z3.is_int(expr)


def _add_poly(left: dict[str | None, int], right: dict[str | None, int]) -> dict[str | None, int]:
    result = left.copy()
    for var, coeff in right.items():
        result[var] = result.get(var, 0) + coeff
        if result[var] == 0:
            del result[var]
    return result


def _scale_poly(poly: dict[str | None, int], factor: int) -> dict[str | None, int]:
    return {var: coeff * factor for var, coeff in poly.items() if coeff * factor != 0}


def _parse_linear(expr) -> dict[str | None, int]:
    if z3.is_int_value(expr):
        return {None: expr.as_long()} if expr.as_long() != 0 else {}
    if _is_var(expr):
        return {expr.decl().name(): 1}
    if z3.is_app_of(expr, z3.Z3_OP_UMINUS):
        return _scale_poly(_parse_linear(expr.arg(0)), -1)
    if z3.is_add(expr):
        result: dict[str | None, int] = {}
        for idx in range(expr.num_args()):
            result = _add_poly(result, _parse_linear(expr.arg(idx)))
        return result
    if z3.is_sub(expr):
        result = _parse_linear(expr.arg(0))
        for idx in range(1, expr.num_args()):
            result = _add_poly(result, _scale_poly(_parse_linear(expr.arg(idx)), -1))
        return result
    if z3.is_mul(expr):
        factors = [_parse_linear(expr.arg(idx)) for idx in range(expr.num_args())]
        constants = [factor.get(None) for factor in factors if set(factor) <= {None}]
        non_constants = [factor for factor in factors if not set(factor) <= {None}]
        if len(non_constants) > 1 or len(constants) + len(non_constants) != len(factors):
            raise ValueError("non-linear multiplication")
        if not non_constants:
            value = 1
            for constant in constants:
                value *= constant
            return {None: value} if value != 0 else {}
        factor = 1
        for constant in constants:
            factor *= constant
        return _scale_poly(non_constants[0], factor)
    raise ValueError(f"unsupported expression in linear parser: {expr!r}")


def parse_copy(constraint):
    if constraint.decl().kind() != z3.Z3_OP_EQ:
        return None
    try:
        poly = _parse_linear(constraint.arg(0) - constraint.arg(1))
    except (ValueError, TypeError, z3.Z3Exception):
        return None

    const = poly.pop(None, 0)
    if len(poly) == 1:
        (name, coeff), = poly.items()
        if abs(coeff) != 1:
            return None
        if const % coeff != 0:
            return None
        return z3.Int(name), z3.IntVal(-const // coeff)
    if len(poly) == 2 and const == 0:
        items = sorted(poly.items())
        (left, left_coeff), (right, right_coeff) = items
        if left_coeff == 1 and right_coeff == -1:
            return z3.Int(left), z3.Int(right)
        if left_coeff == -1 and right_coeff == 1:
            return z3.Int(right), z3.Int(left)
    return None


def subst(expr, remap):
    if not remap:
        return expr
    return z3.substitute(expr, *remap.items())


def _prop_values(constraints: Iterable) -> z3.Goal:
    goal = z3.Goal()
    goal.add(*[z3.simplify(constraint, arith_lhs=True) for constraint in constraints])
    return _apply_tac(_prop_values_t, goal)


def _merge_subs(subs, subs2):
    return {var: subst(value, subs2) for var, value in subs.items()} | subs2


def _get_sub_from_copies(copies):
    parent = {}

    def find(value):
        parent.setdefault(value, value)
        while not parent[value].eq(value):
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    def union(left, right):
        left_root, right_root = find(left), find(right)
        if not left_root.eq(right_root):
            parent[right_root] = left_root

    for left, right in copies:
        union(left, right)

    components = {}
    for value in list(parent):
        components.setdefault(find(value), set()).add(value)

    substitutions = []
    for component in components.values():
        variables, constants = set(), set()
        for value in component:
            if z3.is_int_value(value):
                constants.add(value)
            else:
                variables.add(value)
        assert len(constants) <= 1
        if constants:
            constant, = constants
            substitutions.extend((variable, constant) for variable in variables)
        else:
            representative, *rest = sorted(variables, key=lambda var: var.decl().name())
            substitutions.extend((variable, representative) for variable in rest)
    return substitutions


def _select_copies(constraints):
    copies, rest = [], []
    for constraint in constraints:
        if (copy := parse_copy(constraint)) is not None:
            copies.append(copy)
        else:
            rest.append(constraint)
    return copies, rest


def _subst_constraints(constraints, remap):
    if not constraints:
        return []
    if not remap:
        return list(constraints)
    result = z3.substitute(z3.And(*constraints), *remap.items())
    if z3.is_true(result):
        return []
    if result.decl().kind() != z3.Z3_OP_AND:
        return [result]
    return [result.arg(idx) for idx in range(result.num_args())]


def simplify_z3_constraints(constraints: Iterable) -> set:
    def simplify_step(current):
        copies, rest = _select_copies(_prop_values(current))
        substitutions = dict(_get_sub_from_copies(copies))
        return substitutions, _subst_constraints(rest, substitutions)

    substitutions = {}
    current = [z3.simplify(constraint, arith_lhs=True) for constraint in constraints]
    while True:
        substitutions2, current = simplify_step(current)
        if substitutions2:
            substitutions = _merge_subs(substitutions, substitutions2)
        else:
            assert not (substitutions.keys() & substitutions.values())
            return {var == value for var, value in substitutions.items()} | set(current)


__all__ = ["parse_copy", "simplify_z3_constraints", "subst"]
