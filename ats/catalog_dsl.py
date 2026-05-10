"""YAML DSL loader for ATS module catalog metadata."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import yaml

from ats.analysis import functional_dependency
from ats.catalog import CaseSplit, ConstantTableInfo, HeartbeatInfo, LookupDependencyInfo, ModuleCatalog, ModuleImplementation, ModuleValidationInfo
from ats.ir import Const, Expr, Op, Var
from ats.partition import value_partition
from ats.scheme import parse_expr

ExprParser = Callable[[str], Expr]


def load_catalog_yaml(path: str | Path, *, expr_parser: ExprParser = parse_expr) -> ModuleCatalog:
    with Path(path).open("rt") as file:
        return catalog_from_yaml_data(yaml.safe_load(file), expr_parser=expr_parser)


def catalog_from_yaml(source: str, *, expr_parser: ExprParser = parse_expr) -> ModuleCatalog:
    return catalog_from_yaml_data(yaml.safe_load(source), expr_parser=expr_parser)


def catalog_from_yaml_data(data: Any, *, expr_parser: ExprParser = parse_expr) -> ModuleCatalog:
    if not isinstance(data, Mapping):
        raise TypeError("catalog YAML must be a mapping")
    modules_data = data.get("modules", data)
    if not isinstance(modules_data, Mapping):
        raise TypeError("catalog YAML 'modules' must be a mapping")
    return ModuleCatalog({
        name: module_from_yaml_data(name, module_data, expr_parser=expr_parser)
        for name, module_data in modules_data.items()
    })


def module_from_yaml_data(name: str, data: Mapping[str, Any], *, expr_parser: ExprParser) -> ModuleValidationInfo:
    implementation = _implementation(data["implementation"])
    heartbeat = _heartbeat(data, expr_parser=expr_parser)
    return ModuleValidationInfo(
        name=str(data.get("name", name)),
        implementation=implementation,
        heartbeat=heartbeat,
        input_cols=_str_tuple(data.get("input_cols", ())),
        output_cols=_str_tuple(data.get("output_cols", ())),
        dependencies=_str_tuple(data.get("dependencies", ())),
        lookup_dependencies=tuple(_lookup_dependency(item, expr_parser=expr_parser) for item in data.get("lookup_dependencies", ())),
        constant_tables=tuple(_constant_table(item) for item in data.get("constant_tables", ())),
        specs=_expr_mapping(data.get("specs", {}), expr_parser),
        spec_preconditions=_expr_mapping(data.get("spec_preconditions", {}), expr_parser),
        aux_constraints=_optional_expr(data.get("aux_constraints"), expr_parser),
        frame_precondition=_optional_expr(data.get("frame_precondition"), expr_parser),
        frame_start=_optional_expr(data.get("frame_start"), expr_parser),
        frame_stop=_optional_expr(data.get("frame_stop"), expr_parser),
        lookup_filter=_optional_expr(data.get("lookup_filter"), expr_parser),
        func_deps=tuple(functional_dependency(_str_tuple(item["inputs"]), _str_tuple(item["outputs"])) for item in data.get("func_deps", ())),
        case_splits=_case_split_mapping(data.get("case_splits", {}), expr_parser),
        split_cases=_split_cases(data.get("case_splits", ()), expr_parser=expr_parser),
        simplify_constraints=bool(data.get("simplify_constraints", False)),
    )


def _heartbeat(data: Mapping[str, Any], *, expr_parser: ExprParser) -> HeartbeatInfo:
    heartbeat_data = data.get("heartbeat")
    if heartbeat_data is None:
        heartbeat_data = data
    if not isinstance(heartbeat_data, Mapping):
        raise TypeError("heartbeat must be a mapping")
    return HeartbeatInfo(
        kind=str(heartbeat_data.get("kind", "padding+frame*")),
        stamp_col=str(heartbeat_data["stamp_col"]),
        counter_col=str(heartbeat_data["counter_col"]),
        max_rows=int(heartbeat_data["max_rows"]),
        frame_start=_optional_expr(heartbeat_data.get("frame_start"), expr_parser),
        frame_stop=_optional_expr(heartbeat_data.get("frame_stop"), expr_parser),
        frame_precondition=_optional_expr(heartbeat_data.get("frame_precondition"), expr_parser),
        padding=_optional_expr(heartbeat_data.get("padding"), expr_parser),
        shape_cols=_str_tuple(heartbeat_data.get("shape_cols", ())),
    )


def _implementation(data: str | Mapping[str, Any]) -> ModuleImplementation:
    if isinstance(data, str):
        return ModuleImplementation(frontend=_implementation_frontend_from_path(data), module=data)
    if not isinstance(data, Mapping):
        raise TypeError("implementation must be a string or mapping")
    return ModuleImplementation(frontend=str(data["frontend"]), module=str(data["module"]))


def _implementation_frontend_from_path(path: str) -> str:
    if path.endswith((".ats.scm", ".scm")):
        return "ats-scheme"
    if path.endswith((".ats.json", ".json")):
        return "ats-json"
    return "ats-json"


def _constant_table(data: str | Mapping[str, Any]) -> ConstantTableInfo:
    if isinstance(data, str):
        return ConstantTableInfo(data)
    if not isinstance(data, Mapping):
        raise TypeError("constant table must be a string or mapping")
    return ConstantTableInfo(
        name=str(data["name"]),
        input_cols=_str_tuple(data.get("input_cols", ())),
        output_cols=_str_tuple(data.get("output_cols", ())),
        description=data.get("description"),
    )


def _lookup_dependency(data: Mapping[str, Any], *, expr_parser: ExprParser) -> LookupDependencyInfo:
    return LookupDependencyInfo(
        name=str(data["name"]),
        target_module=str(data["target_module"]),
        target_columns=_str_tuple(data["target_columns"]),
        source_selector=_expr(data["source_selector"], expr_parser),
        source_expressions=tuple(_expr(item, expr_parser) for item in data["source_expressions"]),
        target_specs=_str_tuple(data.get("target_specs", ())),
        replacement_constraint=_optional_expr(data.get("replacement_constraint"), expr_parser),
    )


def _case_split_mapping(data: Any, expr_parser: ExprParser) -> dict[str, Expr]:
    if isinstance(data, Mapping):
        return _expr_mapping(data, expr_parser)
    return {}


def _split_cases(data: Any, *, expr_parser: ExprParser) -> tuple[CaseSplit, ...]:
    if not isinstance(data, list | tuple):
        return ()
    return tuple(_split_case(item, expr_parser=expr_parser) for item in data)


def _split_case(data: Mapping[str, Any], *, expr_parser: ExprParser) -> CaseSplit:
    if not isinstance(data, Mapping):
        raise TypeError("case split must be a mapping")
    name = str(data["name"])
    condition = _expr(data["when"], expr_parser)
    children = tuple(_split_case(item, expr_parser=expr_parser) for item in data.get("children", ()))
    by = data.get("by")
    if by is not None:
        children = (*children, *_split_by(by, expr_parser=expr_parser))
    return CaseSplit(name, condition, children)


def _split_by(data: Mapping[str, Any], *, expr_parser: ExprParser) -> tuple[CaseSplit, ...]:
    if not isinstance(data, Mapping):
        raise TypeError("split 'by' must be a mapping")
    column = str(data["column"])
    values = _split_values(data)
    prefix = str(data.get("name_prefix", column.lower()))
    cases = [CaseSplit(name, condition) for name, condition in value_partition(column, values, name_prefix=prefix)]
    if data.get("other", False):
        cases.append(CaseSplit(str(data.get("other_name", f"{prefix}_other")), _outside_values(column, values)))
    return tuple(cases)


def _split_values(data: Mapping[str, Any]) -> tuple[int, ...]:
    if "values" in data:
        return tuple(int(value) for value in data["values"])
    if "range" in data:
        range_data = data["range"]
        if isinstance(range_data, Mapping):
            start = int(range_data.get("start", 0))
            stop = int(range_data["stop"])
            inclusive = bool(range_data.get("inclusive", True))
        else:
            start, stop = (int(item) for item in range_data)
            inclusive = True
        return tuple(range(start, stop + 1 if inclusive else stop))
    raise KeyError("split 'by' requires either values or range")


def _outside_values(column: str, values: tuple[int, ...]) -> Expr:
    if not values:
        return Const(True)
    sorted_values = tuple(sorted(set(values)))
    if sorted_values == tuple(range(sorted_values[0], sorted_values[-1] + 1)):
        return Op("or!", (Op("<", (Var(column), Const(sorted_values[0]))), Op(">", (Var(column), Const(sorted_values[-1])))))
    return Op("and!", tuple(Op("neq!", (Var(column), Const(value))) for value in sorted_values))


def _expr_mapping(data: Mapping[str, Any], expr_parser: ExprParser) -> dict[str, Expr]:
    if not isinstance(data, Mapping):
        raise TypeError("expression map must be a mapping")
    return {str(name): _expr(value, expr_parser) for name, value in data.items()}


def _optional_expr(value: Any, expr_parser: ExprParser) -> Expr | None:
    if value is None:
        return None
    return _expr(value, expr_parser)


def _expr(value: Any, expr_parser: ExprParser) -> Expr:
    if isinstance(value, bool | int):
        return Const(value)
    if isinstance(value, str):
        return expr_parser(value)
    raise TypeError(f"unsupported expression value: {value!r}")


def _str_tuple(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    return tuple(str(item) for item in value)


__all__ = [
    "catalog_from_yaml",
    "catalog_from_yaml_data",
    "load_catalog_yaml",
    "module_from_yaml_data",
]
