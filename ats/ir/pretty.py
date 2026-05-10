"""Pretty-printing for ATS IR in a Lisp-shaped textual format."""

from __future__ import annotations

from .constraints import Constraint, ConstraintDomain, LookupConstraint, PermutationConstraint, RowConstraint
from .expr import Binding, Const, Expr, Let, Op, Shift, Var
from .module import AtsModule, Column, RangeConstraint


def _indent_lines(text: str, indent: str = "  ") -> str:
    return "\n".join(f"{indent}{line}" if line else line for line in text.splitlines())


def _domain_name(domain: ConstraintDomain) -> str:
    match domain:
        case ConstraintDomain.ALL_ROWS:
            return "all_rows"
        case ConstraintDomain.FIRST_ROW:
            return "first_row"
        case ConstraintDomain.LAST_ROW:
            return "last_row"


def pretty_expr(expr: Expr) -> str:
    match expr:
        case Var(name):
            return name
        case Const(value):
            if isinstance(value, bool):
                return "true" if value else "false"
            if isinstance(value, str):
                return f'"{value}"'
            return str(value)
        case Shift(base, offset):
            return f"(shift {pretty_expr(base)} {offset})"
        case Op(name, args):
            if not args:
                return f"({name})"
            return f"({name} {' '.join(pretty_expr(arg) for arg in args)})"
        case Let(bindings, body):
            bindings_text = " ".join(_pretty_binding(binding) for binding in bindings)
            body_text = pretty_expr(body)
            if "\n" in body_text:
                body_text = "\n" + _indent_lines(body_text)
                return f"(let ({bindings_text}){body_text})"
            return f"(let ({bindings_text}) {body_text})"
        case _:
            assert False, expr


def _pretty_binding(binding: Binding) -> str:
    return f"({binding.name} {pretty_expr(binding.value)})"


def _pretty_range(range_constraint: RangeConstraint) -> str:
    lower = "none" if range_constraint.lower is None else str(range_constraint.lower)
    upper = "none" if range_constraint.upper_exclusive is None else str(range_constraint.upper_exclusive)
    return f"(range {lower} {upper})"


def pretty_column(column: Column) -> str:
    parts = [column.name]
    if column.annotation is not None:
        parts.append(f"(annotation {column.annotation.name})")
    parts.extend(_pretty_range(range_constraint) for range_constraint in column.ranges)
    return f"({' '.join(parts)})"


def pretty_constraint(constraint: Constraint) -> str:
    match constraint:
        case RowConstraint(body, domain, guard, name):
            header = "constraint" if name is None else f"constraint {name}"
            parts = [f"({header}"]
            if domain != ConstraintDomain.ALL_ROWS:
                parts.append(f"  (domain {_domain_name(domain)})")
            if guard is not None:
                parts.append(f"  (guard {pretty_expr(guard)})")
            body_text = _indent_lines(pretty_expr(body))
            parts.append(body_text)
            parts.append(")")
            return "\n".join(parts)
        case LookupConstraint(name):
            if name is None:
                return "(lookup-constraint)"
            return f"(lookup-constraint {name})"
        case PermutationConstraint(name):
            if name is None:
                return "(permutation-constraint)"
            return f"(permutation-constraint {name})"
        case _:
            assert False, constraint


def pretty_module(module: AtsModule) -> str:
    parts = [f"(module {module.name}"]

    if module.metadata:
        metadata_lines = ["(metadata"]
        for key, value in sorted(module.metadata.items()):
            metadata_lines.append(f"  ({key} {pretty_expr(Const(value))})")
        metadata_lines.append(")")
        parts.append(_indent_lines("\n".join(metadata_lines)))

    if module.columns:
        columns_lines = ["(columns"]
        columns_lines.extend(f"  {pretty_column(column)}" for column in module.columns)
        columns_lines.append(")")
        parts.append(_indent_lines("\n".join(columns_lines)))

    if module.constraints:
        constraints_lines = ["(constraints"]
        constraints_lines.extend(_indent_lines(pretty_constraint(constraint), "  ") for constraint in module.constraints)
        constraints_lines.append(")")
        parts.append(_indent_lines("\n".join(constraints_lines)))

    parts.append(")")
    return "\n".join(parts)
