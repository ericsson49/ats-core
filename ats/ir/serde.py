"""Serialization helpers for ATS IR.

The on-disk format is a small tagged JSON representation. It is intentionally
boring: stable enough for cached frontend output, easy to diff, and independent
of any source frontend.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .constraints import Constraint, ConstraintDomain, LookupConstraint, PermutationConstraint, RowConstraint
from .expr import Binding, Const, Expr, Let, Op, Shift, Var
from .module import AtsModule, Column, ColumnAnnotation, RangeConstraint

FORMAT = "ats-ir"
VERSION = 1


def expr_to_data(expr: Expr) -> dict[str, Any]:
    match expr:
        case Var(name):
            return {"kind": "var", "name": name}
        case Const(value):
            return {"kind": "const", "value": value}
        case Binding():
            raise TypeError("Binding is not an expression")
        case Let(bindings, body):
            return {
                "kind": "let",
                "bindings": [
                    {"name": binding.name, "value": expr_to_data(binding.value)}
                    for binding in bindings
                ],
                "body": expr_to_data(body),
            }
        case Shift(base, offset):
            return {"kind": "shift", "base": expr_to_data(base), "offset": offset}
        case Op(name, args):
            return {"kind": "op", "name": name, "args": [expr_to_data(arg) for arg in args]}
        case _:
            raise TypeError(f"unsupported ATS expression: {expr!r}")


def expr_from_data(data: dict[str, Any]) -> Expr:
    kind = _kind(data)
    match kind:
        case "var":
            return Var(str(data["name"]))
        case "const":
            value = data["value"]
            if not isinstance(value, bool | int | str):
                raise TypeError(f"unsupported constant value: {value!r}")
            return Const(value)
        case "let":
            return Let(
                tuple(
                    Binding(str(binding["name"]), expr_from_data(binding["value"]))
                    for binding in data.get("bindings", ())
                ),
                expr_from_data(data["body"]),
            )
        case "shift":
            base = expr_from_data(data["base"])
            if not isinstance(base, Var):
                raise TypeError(f"shift base must be a variable: {base!r}")
            return Shift(base, int(data["offset"]))
        case "op":
            return Op(str(data["name"]), tuple(expr_from_data(arg) for arg in data.get("args", ())))
        case _:
            raise ValueError(f"unknown expression kind: {kind!r}")


def constraint_to_data(constraint: Constraint) -> dict[str, Any]:
    match constraint:
        case RowConstraint(body, domain, guard, name):
            data: dict[str, Any] = {
                "kind": "row",
                "body": expr_to_data(body),
            }
            if domain != ConstraintDomain.ALL_ROWS:
                data["domain"] = domain.value
            if guard is not None:
                data["guard"] = expr_to_data(guard)
            if name is not None:
                data["name"] = name
            return data
        case LookupConstraint(name):
            return {"kind": "lookup", "name": name}
        case PermutationConstraint(name):
            return {"kind": "permutation", "name": name}
        case _:
            raise TypeError(f"unsupported ATS constraint: {constraint!r}")


def constraint_from_data(data: dict[str, Any]) -> Constraint:
    kind = _kind(data)
    match kind:
        case "row":
            return RowConstraint(
                body=expr_from_data(data["body"]),
                domain=ConstraintDomain(data.get("domain", ConstraintDomain.ALL_ROWS.value)),
                guard=expr_from_data(data["guard"]) if data.get("guard") is not None else None,
                name=data.get("name"),
            )
        case "lookup":
            return LookupConstraint(data.get("name"))
        case "permutation":
            return PermutationConstraint(data.get("name"))
        case _:
            raise ValueError(f"unknown constraint kind: {kind!r}")


def module_to_data(module: AtsModule) -> dict[str, Any]:
    return {
        "format": FORMAT,
        "version": VERSION,
        "module": {
            "name": module.name,
            "metadata": dict(sorted(module.metadata.items())),
            "columns": [column_to_data(column) for column in module.columns],
            "constraints": [constraint_to_data(constraint) for constraint in module.constraints],
        },
    }


def module_from_data(data: dict[str, Any]) -> AtsModule:
    if data.get("format") != FORMAT:
        raise ValueError(f"unsupported ATS IR format: {data.get('format')!r}")
    if data.get("version") != VERSION:
        raise ValueError(f"unsupported ATS IR version: {data.get('version')!r}")
    module_data = data["module"]
    return AtsModule(
        name=str(module_data["name"]),
        metadata={str(key): str(value) for key, value in module_data.get("metadata", {}).items()},
        columns=tuple(column_from_data(column) for column in module_data.get("columns", ())),
        constraints=tuple(constraint_from_data(constraint) for constraint in module_data.get("constraints", ())),
    )


def column_to_data(column: Column) -> dict[str, Any]:
    data: dict[str, Any] = {
        "name": column.name,
        "ranges": [range_to_data(range_constraint) for range_constraint in column.ranges],
    }
    if column.annotation is not None:
        data["annotation"] = column.annotation.name
    return data


def column_from_data(data: dict[str, Any]) -> Column:
    return Column(
        name=str(data["name"]),
        annotation=ColumnAnnotation(str(data["annotation"])) if data.get("annotation") is not None else None,
        ranges=tuple(range_from_data(range_data) for range_data in data.get("ranges", ())),
    )


def range_to_data(range_constraint: RangeConstraint) -> dict[str, Any]:
    return {
        "lower": range_constraint.lower,
        "upper_exclusive": range_constraint.upper_exclusive,
    }


def range_from_data(data: dict[str, Any]) -> RangeConstraint:
    return RangeConstraint(
        lower=data.get("lower"),
        upper_exclusive=data.get("upper_exclusive"),
    )


def module_to_json(module: AtsModule, *, indent: int | None = 2) -> str:
    return json.dumps(module_to_data(module), indent=indent, sort_keys=True) + "\n"


def module_from_json(source: str) -> AtsModule:
    return module_from_data(json.loads(source))


def write_module_json(module: AtsModule, path: str | Path) -> None:
    Path(path).write_text(module_to_json(module))


def read_module_json(path: str | Path) -> AtsModule:
    return module_from_json(Path(path).read_text())


def _kind(data: dict[str, Any]) -> str:
    try:
        return str(data["kind"])
    except KeyError as exc:
        raise KeyError(f"serialized ATS node is missing 'kind': {data!r}") from exc


__all__ = [
    "FORMAT",
    "VERSION",
    "column_from_data",
    "column_to_data",
    "constraint_from_data",
    "constraint_to_data",
    "expr_from_data",
    "expr_to_data",
    "module_from_data",
    "module_from_json",
    "module_to_data",
    "module_to_json",
    "range_from_data",
    "range_to_data",
    "read_module_json",
    "write_module_json",
]
