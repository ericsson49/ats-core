"""Catalog data structures for ATS validation targets."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping

from ats.analysis import FunctionalDependency
from ats.ir import Binding, Const, Expr, Let, Op, Shift, Var
from ats.partition import conditions_to_expr


def _and_exprs(expressions: list[Expr]) -> Expr | None:
    if not expressions:
        return None
    if len(expressions) == 1:
        return expressions[0]
    return Op("and!", tuple(expressions))


def _subst_expr(expr: Expr, substitutions: Mapping[str, Expr]) -> Expr:
    match expr:
        case Var(name) if name in substitutions:
            return substitutions[name]
        case Var() | Const():
            return expr
        case Shift(base, offset):
            base_ = _subst_expr(base, substitutions)
            if not isinstance(base_, Var):
                raise TypeError(f"cannot substitute non-variable shift base in lookup spec: {base_!r}")
            return Shift(base_, offset)
        case Let(bindings, body):
            bindings_ = tuple(Binding(binding.name, _subst_expr(binding.value, substitutions)) for binding in bindings)
            bound_names = {binding.name for binding in bindings_}
            body_substitutions = {key: value for key, value in substitutions.items() if key not in bound_names}
            return Let(bindings_, _subst_expr(body, body_substitutions))
        case Op(name, args):
            return Op(name, tuple(_subst_expr(arg, substitutions) for arg in args))
        case _:
            raise TypeError(f"unsupported ATS expression: {expr!r}")


def _lookup_constraint(catalog: "ModuleCatalog", lookup: "LookupDependencyInfo") -> Expr | None:
    constraints: list[Expr] = []
    if lookup.replacement_constraint is not None:
        constraints.append(lookup.replacement_constraint)

    if lookup.target_specs:
        target = catalog.get(lookup.target_module)
        substitutions = dict(zip(lookup.target_columns, lookup.source_expressions, strict=True))
        for spec_name in lookup.target_specs:
            try:
                spec = target.specs[spec_name]
            except KeyError as exc:
                available = ", ".join(sorted(target.specs))
                raise KeyError(
                    f"lookup {lookup.name!r} references unknown spec {spec_name!r} "
                    f"on module {lookup.target_module!r}; available specs: {available}"
                ) from exc
            constraints.append(_subst_expr(spec, substitutions))

    replacement = _and_exprs(constraints)
    if replacement is None:
        return None
    return Op("==>", (lookup.source_selector, replacement))


@dataclass(eq=True, frozen=True)
class ModuleImplementation:
    """Where the implementation constraints for a module come from."""

    frontend: str
    module: str


@dataclass(eq=True, frozen=True)
class ConstantTableInfo:
    name: str
    input_cols: tuple[str, ...] = ()
    output_cols: tuple[str, ...] = ()
    description: str | None = None


@dataclass(eq=True, frozen=True)
class LookupDependencyInfo:
    """A local lookup into another module, plus the specs used to replace it."""

    name: str
    target_module: str
    target_columns: tuple[str, ...]
    source_selector: Expr
    source_expressions: tuple[Expr, ...]
    target_specs: tuple[str, ...] = ()
    replacement_constraint: Expr | None = None

    def __post_init__(self):
        if len(self.target_columns) != len(self.source_expressions):
            raise ValueError(
                f"lookup {self.name!r} maps {len(self.source_expressions)} source expressions "
                f"to {len(self.target_columns)} target columns"
            )


@dataclass(eq=True, frozen=True)
class HeartbeatInfo:
    """Frame-shape metadata for the common padding-plus-bounded-frames layout."""

    stamp_col: str
    counter_col: str
    max_rows: int
    frame_start: Expr | None = None
    frame_stop: Expr | None = None
    frame_precondition: Expr | None = None
    padding: Expr | None = None
    shape_cols: tuple[str, ...] = ()
    kind: str = "padding+frame*"


@dataclass(eq=True, frozen=True)
class CaseSplit:
    """A recursive case split used to partition validation queries."""

    name: str
    condition: Expr
    children: tuple["CaseSplit", ...] = ()

    def leaf_cases(self, *, prefix: str = "", ancestors: tuple[Expr, ...] = ()) -> tuple[tuple[str, Expr], ...]:
        label = f"{prefix}/{self.name}" if prefix else self.name
        constraints = (*ancestors, self.condition)
        if not self.children:
            condition = conditions_to_expr(constraints)
            assert condition is not None
            return ((label, condition),)
        return tuple(
            case
            for child in self.children
            for case in child.leaf_cases(prefix=label, ancestors=constraints)
        )


@dataclass(eq=True, frozen=True)
class ModuleValidationInfo:
    name: str
    implementation: ModuleImplementation
    input_cols: tuple[str, ...] = ()
    output_cols: tuple[str, ...] = ()
    heartbeat: HeartbeatInfo | None = None
    stamp_col: str | None = None
    counter_col: str | None = None
    max_rows: int | None = None
    dependencies: tuple[str, ...] = ()
    lookup_dependencies: tuple[LookupDependencyInfo, ...] = ()
    constant_tables: tuple[ConstantTableInfo, ...] = ()
    specs: Mapping[str, Expr] = field(default_factory=dict)
    spec_preconditions: Mapping[str, Expr] = field(default_factory=dict)
    aux_constraints: Expr | None = None
    frame_precondition: Expr | None = None
    frame_start: Expr | None = None
    frame_stop: Expr | None = None
    lookup_filter: Expr | None = None
    func_deps: tuple[FunctionalDependency, ...] = ()
    case_splits: Mapping[str, Expr] = field(default_factory=dict)
    split_cases: tuple[CaseSplit, ...] = ()
    simplify_constraints: bool = False

    def __post_init__(self):
        heartbeat = self.heartbeat
        if heartbeat is None:
            if self.stamp_col is None or self.counter_col is None or self.max_rows is None:
                raise ValueError("module metadata requires either heartbeat or stamp_col/counter_col/max_rows")
            heartbeat = HeartbeatInfo(
                stamp_col=self.stamp_col,
                counter_col=self.counter_col,
                max_rows=self.max_rows,
                frame_start=self.frame_start,
                frame_stop=self.frame_stop,
                frame_precondition=self.frame_precondition,
            )
        object.__setattr__(self, "heartbeat", heartbeat)
        object.__setattr__(self, "stamp_col", heartbeat.stamp_col)
        object.__setattr__(self, "counter_col", heartbeat.counter_col)
        object.__setattr__(self, "max_rows", heartbeat.max_rows)
        object.__setattr__(self, "frame_start", heartbeat.frame_start)
        object.__setattr__(self, "frame_stop", heartbeat.frame_stop)
        object.__setattr__(self, "frame_precondition", heartbeat.frame_precondition)
        object.__setattr__(self, "specs", MappingProxyType(dict(self.specs)))
        object.__setattr__(self, "spec_preconditions", MappingProxyType(dict(self.spec_preconditions)))
        object.__setattr__(self, "case_splits", MappingProxyType(dict(self.case_splits)))
        object.__setattr__(self, "split_cases", tuple(self.split_cases))

    def validation_cases(self) -> tuple[tuple[str | None, Expr | None], ...]:
        if self.split_cases:
            return tuple(case for split in self.split_cases for case in split.leaf_cases())
        if self.case_splits:
            return tuple(self.case_splits.items())
        return ((None, None),)

    def uniqueness_kwargs(self) -> dict:
        return {
            "max_rows": self.max_rows,
            "stamp_col": self.stamp_col,
            "counter_col": self.counter_col,
            "input_cols": self.input_cols,
            "output_cols": self.output_cols,
            "func_deps": self.func_deps,
            "aux_constraints": self.aux_constraints,
            "frame_precondition": self.frame_precondition,
            "frame_start": self.frame_start,
            "frame_stop": self.frame_stop,
            "lookup_filter": self.lookup_filter,
            "simplify_constraints": self.simplify_constraints,
        }

    def test_generation_kwargs(self) -> dict:
        return {
            "stamp_col": self.stamp_col,
            "counter_col": self.counter_col,
            "max_rows": self.max_rows,
            "frame_precondition": self.frame_precondition,
            "aux_constraints": self.aux_constraints,
            "frame_start": self.frame_start,
            "frame_stop": self.frame_stop,
        }

    def correctness_kwargs(self, spec_name: str) -> dict:
        try:
            spec = self.specs[spec_name]
        except KeyError as exc:
            available = ", ".join(sorted(self.specs))
            raise KeyError(
                f"unknown spec {spec_name!r} for module {self.name!r}; available specs: {available}"
            ) from exc
        frame_precondition = self.frame_precondition
        spec_precondition = self.spec_preconditions.get(spec_name)
        if spec_precondition is not None:
            frame_precondition = _and_exprs([
                expr for expr in (frame_precondition, spec_precondition)
                if expr is not None
            ])
        return {
            "spec": spec,
            "frame_start": self.frame_start,
            "frame_stop": self.frame_stop,
            "row_limit": self.max_rows + 1,
            "frame_precondition": frame_precondition,
            "aux_constraints": self.aux_constraints,
            "lookup_filter": self.lookup_filter,
            "simplify_constraints": self.simplify_constraints,
        }


@dataclass(eq=True, frozen=True)
class ModuleCatalog:
    modules: Mapping[str, ModuleValidationInfo]

    def __post_init__(self):
        object.__setattr__(self, "modules", MappingProxyType(dict(self.modules)))

    def get(self, name: str) -> ModuleValidationInfo:
        try:
            return self.modules[name]
        except KeyError as exc:
            available = ", ".join(sorted(self.modules))
            raise KeyError(f"unknown module {name!r}; available modules: {available}") from exc

    def dependency_order(self, name: str) -> tuple[str, ...]:
        visited: set[str] = set()
        visiting: set[str] = set()
        order: list[str] = []

        def visit(module_name: str) -> None:
            if module_name in visited:
                return
            if module_name in visiting:
                raise ValueError(f"module dependency cycle detected at {module_name!r}")
            visiting.add(module_name)
            module = self.get(module_name)
            for dependency in module.dependencies:
                visit(dependency)
            for lookup in module.lookup_dependencies:
                visit(lookup.target_module)
            visiting.remove(module_name)
            visited.add(module_name)
            order.append(module_name)

        visit(name)
        return tuple(order)

    def dependency_specs(self, name: str) -> tuple[Expr, ...]:
        specs: list[Expr] = []
        for dependency in self.dependency_order(name):
            if dependency == name:
                continue
            if dependency not in self.get(name).dependencies:
                continue
            specs.extend(self.get(dependency).specs.values())
        return tuple(specs)

    def lookup_dependency_constraints(self, name: str) -> tuple[Expr, ...]:
        constraints = []
        for lookup in self.get(name).lookup_dependencies:
            constraint = _lookup_constraint(self, lookup)
            if constraint is not None:
                constraints.append(constraint)
        return tuple(constraints)

    def aux_constraints_for_tests(self, name: str) -> Expr | None:
        module = self.get(name)
        constraints = list(self.dependency_specs(name))
        constraints.extend(self.lookup_dependency_constraints(name))
        if module.aux_constraints is not None:
            constraints.append(module.aux_constraints)
        return _and_exprs(constraints)

    def test_generation_kwargs(self, name: str) -> dict:
        module = self.get(name)
        kwargs = module.test_generation_kwargs()
        kwargs["aux_constraints"] = self.aux_constraints_for_tests(name)
        return kwargs

    def uniqueness_kwargs(self, name: str) -> dict:
        module = self.get(name)
        kwargs = module.uniqueness_kwargs()
        kwargs["aux_constraints"] = self.aux_constraints_for_tests(name)
        return kwargs

    def correctness_kwargs(self, name: str, spec_name: str) -> dict:
        module = self.get(name)
        kwargs = module.correctness_kwargs(spec_name)
        kwargs["aux_constraints"] = self.aux_constraints_for_tests(name)
        return kwargs


__all__ = [
    "CaseSplit",
    "ConstantTableInfo",
    "HeartbeatInfo",
    "LookupDependencyInfo",
    "ModuleCatalog",
    "ModuleImplementation",
    "ModuleValidationInfo",
]
