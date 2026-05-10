"""Z3 lowering for ATS IR."""

from __future__ import annotations

from collections.abc import Mapping

import z3

from ats.ir import AtsModule, Column, Const, ConstraintDomain, Expr, Let, Op, RowConstraint, Shift, Var

Z3Expr = z3.ArithRef | z3.BoolRef


def _var_name(name: str, row: int | None, prefix: str) -> str:
    if row is None:
        return f"{prefix}{name}"
    return f"{prefix}{name}_{row}"


def _as_bool(expr: Z3Expr) -> z3.BoolRef:
    if z3.is_bool(expr):
        return expr
    return expr != 0


def _subst_vars(expr: Expr, substitutions: Mapping[str, Expr]) -> Expr:
    match expr:
        case Var(name) if name in substitutions:
            return substitutions[name]
        case Var() | Const():
            return expr
        case Shift(base, offset):
            base_ = _subst_vars(base, substitutions)
            if not isinstance(base_, Var):
                raise TypeError(f"shift base must remain a variable after substitution: {base_!r}")
            return Shift(base_, offset)
        case Let(bindings, body):
            bindings_ = tuple(type(binding)(binding.name, _subst_vars(binding.value, substitutions)) for binding in bindings)
            substitutions_ = substitutions | {binding.name: binding.value for binding in bindings_}
            return _subst_vars(body, substitutions_)
        case Op(name, args):
            return Op(name, tuple(_subst_vars(arg, substitutions) for arg in args))
        case _:
            raise TypeError(f"unsupported ATS expression: {expr!r}")


def _desugar_op(expr: Op) -> Expr:
    match expr:
        case Op("begin", args):
            return Op("and!", args)
        case Op("<==", (a, b)):
            return Op("==>", (b, a))
        case Op("<==>", (a, b)):
            return Op("and!", (Op("==>", (a, b)), Op("<==", (a, b))))
        case Op("if-zero", (a, b)):
            return Op("==>", (Op("eq!", (a, Const(0))), b))
        case Op("if-zero", (a, b, c)):
            return Op("ite!", (Op("eq!", (a, Const(0))), b, c))
        case Op("if-not-zero", (a, b)):
            return Op("==>", (Op("neq!", (a, Const(0))), b))
        case Op("if-not-zero", (a, b, c)):
            return Op("ite!", (Op("neq!", (a, Const(0))), b, c))
        case Op("vanishes!", (a,)):
            return Op("eq!", (a, Const(0)))
        case _:
            return expr


def expr_to_z3(expr: Expr, row: int | None = None, prefix: str = "") -> Z3Expr:
    match expr:
        case Const(value):
            if isinstance(value, bool):
                return z3.BoolVal(value)
            if isinstance(value, int):
                return z3.IntVal(value)
            raise TypeError(f"string constants are not supported by the Z3 integer backend: {value!r}")
        case Var(name):
            return z3.Int(_var_name(name, row, prefix))
        case Shift(base, offset):
            if row is None:
                raise ValueError("cannot lower Shift without a concrete row")
            return z3.Int(_var_name(base.name, row + offset, prefix))
        case Let(bindings, body):
            substitutions = {binding.name: binding.value for binding in bindings}
            return expr_to_z3(_subst_vars(body, substitutions), row=row, prefix=prefix)
        case Op():
            return _op_to_z3(_desugar_op(expr), row=row, prefix=prefix)
        case _:
            raise TypeError(f"unsupported ATS expression: {expr!r}")


def _op_to_z3(expr: Expr, row: int | None, prefix: str) -> Z3Expr:
    if not isinstance(expr, Op):
        return expr_to_z3(expr, row=row, prefix=prefix)

    name, args = expr.name, expr.args
    match name, args:
        case "==>", (a, b):
            return z3.Implies(_as_bool(expr_to_z3(a, row=row, prefix=prefix)), _as_bool(expr_to_z3(b, row=row, prefix=prefix)))
        case "and!", _:
            return z3.And(*[_as_bool(expr_to_z3(arg, row=row, prefix=prefix)) for arg in args])
        case "or!", _:
            return z3.Or(*[_as_bool(expr_to_z3(arg, row=row, prefix=prefix)) for arg in args])
        case "not!", (a,):
            return z3.Not(_as_bool(expr_to_z3(a, row=row, prefix=prefix)))
        case "ite!", (a, b, c):
            return z3.If(_as_bool(expr_to_z3(a, row=row, prefix=prefix)), expr_to_z3(b, row=row, prefix=prefix), expr_to_z3(c, row=row, prefix=prefix))
        case "eq!", (a, b):
            return expr_to_z3(a, row=row, prefix=prefix) == expr_to_z3(b, row=row, prefix=prefix)
        case "neq!", (a, b):
            return expr_to_z3(a, row=row, prefix=prefix) != expr_to_z3(b, row=row, prefix=prefix)
        case ">", (a, b):
            return expr_to_z3(a, row=row, prefix=prefix) > expr_to_z3(b, row=row, prefix=prefix)
        case ">=", (a, b):
            return expr_to_z3(a, row=row, prefix=prefix) >= expr_to_z3(b, row=row, prefix=prefix)
        case "<", (a, b):
            return expr_to_z3(a, row=row, prefix=prefix) < expr_to_z3(b, row=row, prefix=prefix)
        case "<=", (a, b):
            return expr_to_z3(a, row=row, prefix=prefix) <= expr_to_z3(b, row=row, prefix=prefix)
        case "+", _:
            return z3.Sum(*[expr_to_z3(arg, row=row, prefix=prefix) for arg in args])
        case "-", (a,):
            return -expr_to_z3(a, row=row, prefix=prefix)
        case "-", (a, b):
            return expr_to_z3(a, row=row, prefix=prefix) - expr_to_z3(b, row=row, prefix=prefix)
        case "-", (a, *bs):
            return expr_to_z3(a, row=row, prefix=prefix) - z3.Sum(*[expr_to_z3(b, row=row, prefix=prefix) for b in bs])
        case "*", _:
            return z3.Product(*[expr_to_z3(arg, row=row, prefix=prefix) for arg in args])
        case "/", (a, b):
            return expr_to_z3(a, row=row, prefix=prefix) / expr_to_z3(b, row=row, prefix=prefix)
        case "%", (a, b):
            return expr_to_z3(a, row=row, prefix=prefix) % expr_to_z3(b, row=row, prefix=prefix)
        case "^", (a, b):
            return expr_to_z3(a, row=row, prefix=prefix) ** expr_to_z3(b, row=row, prefix=prefix)
        case "~", (a,):
            return z3.If(expr_to_z3(a, row=row, prefix=prefix) != 0, z3.IntVal(1), z3.IntVal(0))
        case _ if name.startswith("UF_"):
            uf_name = name[3:]
            arg_sorts = [z3.IntSort() for _ in args]
            function = z3.Function(uf_name, *arg_sorts, z3.IntSort())
            return function(*[expr_to_z3(arg, row=row, prefix=prefix) for arg in args])
        case _:
            raise NotImplementedError(f"unsupported ATS operator: {name!r}")


def constraint_to_z3(constraint: RowConstraint, row: int, n_rows: int | None = None, prefix: str = "") -> z3.BoolRef | None:
    if constraint.domain == ConstraintDomain.FIRST_ROW and row != 0:
        return None
    if constraint.domain == ConstraintDomain.LAST_ROW:
        if n_rows is None:
            raise ValueError("n_rows is required for last-row constraints")
        if row != n_rows - 1:
            return None

    body = _as_bool(expr_to_z3(constraint.body, row=row, prefix=prefix))
    if constraint.guard is None:
        return body
    return z3.Implies(_as_bool(expr_to_z3(constraint.guard, row=row, prefix=prefix)), body)


def column_range_constraints_to_z3(column: Column, row: int, prefix: str = "") -> tuple[z3.BoolRef, ...]:
    var = z3.Int(_var_name(column.name, row, prefix))
    constraints = []
    for range_constraint in column.ranges:
        if range_constraint.lower is not None:
            constraints.append(var >= range_constraint.lower)
        if range_constraint.upper_exclusive is not None:
            constraints.append(var < range_constraint.upper_exclusive)
    return tuple(constraints)


def module_row_constraints_to_z3(module: AtsModule, row: int, n_rows: int | None = None, prefix: str = "") -> tuple[z3.BoolRef, ...]:
    constraints: list[z3.BoolRef] = []
    for column in module.columns:
        constraints.extend(column_range_constraints_to_z3(column, row=row, prefix=prefix))
    for constraint in module.constraints:
        if not isinstance(constraint, RowConstraint):
            raise NotImplementedError(f"cannot lower non-row constraint to Z3 yet: {constraint!r}")
        constraint_z3 = constraint_to_z3(constraint, row=row, n_rows=n_rows, prefix=prefix)
        if constraint_z3 is not None:
            constraints.append(constraint_z3)
    return tuple(constraints)
