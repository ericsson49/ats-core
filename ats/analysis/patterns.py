"""Initial ATS pattern recognizers over normalized IR."""

from __future__ import annotations

from collections.abc import Iterable

from ats.ir import AtsModule, Column, Const, Expr, Let, Op, RowConstraint, Shift, Var

from .atoms import Atom, BoolAffineAtom, ByteDecompAtom, DivModAtom


def _unwrap_lets(expr: Expr) -> Expr:
    while isinstance(expr, Let):
        expr = expr.body
    return expr


def _is_int_const(expr: Expr, value: int | None = None) -> bool:
    if isinstance(expr, Const) and isinstance(expr.value, int):
        return value is None or expr.value == value
    return False


def _int_const_value(expr: Expr) -> int | None:
    if isinstance(expr, Const) and isinstance(expr.value, int):
        return expr.value
    return None


def _is_bool_column(column: Column) -> bool:
    return any(r.lower == 0 and r.upper_exclusive == 2 for r in column.ranges)


def _flatten_op(name: str, expr: Expr) -> tuple[Expr, ...]:
    expr = _unwrap_lets(expr)
    if isinstance(expr, Op) and expr.name == name:
        flat = []
        for arg in expr.args:
            flat.extend(_flatten_op(name, arg))
        return tuple(flat)
    return (expr,)


def _split_eq(expr: Expr) -> tuple[Expr, Expr] | None:
    expr = _unwrap_lets(expr)
    if isinstance(expr, Op) and expr.name == "eq!" and len(expr.args) == 2:
        return expr.args[0], expr.args[1]
    return None


def _match_mul_const_var(expr: Expr) -> tuple[int, Var] | None:
    expr = _unwrap_lets(expr)
    if not isinstance(expr, Op) or expr.name != "*" or len(expr.args) != 2:
        return None
    a, b = expr.args
    if isinstance(a, Const) and isinstance(a.value, int) and isinstance(b, Var):
        return a.value, b
    if isinstance(b, Const) and isinstance(b.value, int) and isinstance(a, Var):
        return b.value, a
    return None


def _match_divmod_sum(expr: Expr) -> tuple[int, Var, Var] | None:
    terms = _flatten_op("+", expr)
    if len(terms) != 2:
        return None

    mul_term = _match_mul_const_var(terms[0])
    rem_term = terms[1]
    if mul_term is None:
        mul_term = _match_mul_const_var(terms[1])
        rem_term = terms[0]
    if mul_term is None or not isinstance(rem_term, Var):
        return None

    radix, quotient = mul_term
    return radix, quotient, rem_term


def _match_byte_sum(expr: Expr) -> tuple[Var, ...] | None:
    terms = _flatten_op("+", expr)
    bytes_: list[tuple[int, Var]] = []
    for index, term in enumerate(terms):
        if index == 0 and isinstance(term, Var):
            bytes_.append((1, term))
            continue
        match_ = _match_mul_const_var(term)
        if match_ is None:
            return None
        coeff, var = match_
        bytes_.append((coeff, var))

    expected = 1
    result: list[Var] = []
    for coeff, var in bytes_:
        if coeff != expected:
            return None
        result.append(var)
        expected *= 256
    return tuple(result)


def _contains_var(expr: Expr, var: Var) -> bool:
    expr = _unwrap_lets(expr)
    match expr:
        case Var(name):
            return name == var.name
        case Const():
            return False
        case Shift(base, _):
            return base.name == var.name
        case Let(bindings, body):
            return any(_contains_var(binding.value, var) for binding in bindings) or _contains_var(body, var)
        case Op(_, args):
            return any(_contains_var(arg, var) for arg in args)
        case _:
            assert False, expr


def _match_bool_affine_expr(expr: Expr, bool_vars: set[str]) -> tuple[Var, Expr, Expr] | None:
    expr = _unwrap_lets(expr)
    terms = _flatten_op("+", expr)
    if len(terms) != 2:
        return None

    affine_term = None
    base_term = None
    for candidate in terms:
        candidate = _unwrap_lets(candidate)
        if isinstance(candidate, Op) and candidate.name == "*" and len(candidate.args) == 2:
            left, right = candidate.args
            if isinstance(left, Var) and left.name in bool_vars:
                affine_term = (left, right)
                base_term = terms[0] if candidate is terms[1] else terms[1]
                break
            if isinstance(right, Var) and right.name in bool_vars:
                affine_term = (right, left)
                base_term = terms[0] if candidate is terms[1] else terms[1]
                break
    if affine_term is None:
        return None

    flag, delta = affine_term
    delta = _unwrap_lets(delta)
    if not isinstance(delta, Op) or delta.name != "-" or len(delta.args) != 2:
        return None
    e1, e0 = delta.args
    if base_term != e0:
        return None
    return flag, e0, e1


def _column_by_name(module: AtsModule, name: str) -> Column | None:
    for column in module.columns:
        if column.name == name:
            return column
    return None


def _recognize_divmod(constraint: RowConstraint, module: AtsModule) -> DivModAtom | None:
    split = _split_eq(constraint.body)
    if split is None:
        return None
    lhs, rhs = split

    for x_side, sum_side in ((lhs, rhs), (rhs, lhs)):
        if not isinstance(x_side, Var):
            continue
        match_ = _match_divmod_sum(sum_side)
        if match_ is None:
            continue
        radix, quotient, remainder = match_
        column = _column_by_name(module, remainder.name)
        if column is None or not any(r.lower == 0 and r.upper_exclusive == radix for r in column.ranges):
            continue
        return DivModAtom(
            x=x_side,
            quotient=quotient,
            remainder=remainder,
            radix=radix,
            source_constraint=constraint.name,
        )
    return None


def _recognize_byte_decomp(constraint: RowConstraint, module: AtsModule) -> ByteDecompAtom | None:
    split = _split_eq(constraint.body)
    if split is None:
        return None
    lhs, rhs = split

    for x_side, sum_side in ((lhs, rhs), (rhs, lhs)):
        if not isinstance(x_side, Var):
            continue
        bytes_ = _match_byte_sum(sum_side)
        if bytes_ is None or len(bytes_) < 2:
            continue
        if not all(
            (column := _column_by_name(module, byte.name)) is not None
            and any(r.lower == 0 and r.upper_exclusive == 256 for r in column.ranges)
            for byte in bytes_
        ):
            continue
        return ByteDecompAtom(
            x=x_side,
            bytes=bytes_,
            source_constraint=constraint.name,
        )
    return None


def _recognize_bool_affine(constraint: RowConstraint, module: AtsModule) -> BoolAffineAtom | None:
    bool_vars = {column.name for column in module.columns if _is_bool_column(column)}
    if not bool_vars:
        return None

    split = _split_eq(constraint.body)
    if split is None:
        return None
    lhs, rhs = split

    for output, affine_expr in ((lhs, rhs), (rhs, lhs)):
        if not isinstance(output, Var):
            continue
        match_ = _match_bool_affine_expr(affine_expr, bool_vars)
        if match_ is None:
            continue
        flag, when_false, when_true = match_
        if _contains_var(when_false, output) or _contains_var(when_true, output):
            continue
        return BoolAffineAtom(
            flag=flag,
            when_false=when_false,
            when_true=when_true,
            output=output,
            source_constraint=constraint.name,
        )
    return None


def recognize_constraint_patterns(constraint: RowConstraint, module: AtsModule) -> tuple[Atom, ...]:
    matches: list[Atom] = []
    for recognizer in (_recognize_divmod, _recognize_byte_decomp, _recognize_bool_affine):
        atom = recognizer(constraint, module)
        if atom is not None:
            matches.append(atom)
    return tuple(matches)


def recognize_module_patterns(module: AtsModule) -> tuple[Atom, ...]:
    matches: list[Atom] = []
    for constraint in module.constraints:
        if isinstance(constraint, RowConstraint):
            matches.extend(recognize_constraint_patterns(constraint, module))
    return tuple(matches)
