"""Scheme-like surface language for ATS modules and expressions.

This layer is intentionally small and total. It supports convenient authoring
forms such as constants, inline functions, and finite reducers, then elaborates
them away into the explicit ``ats.ir`` representation consumed by analyses and
backends.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TypeAlias

from ats.ir import AtsModule, Binding, Column, ColumnAnnotation, Const, ConstraintDomain, Expr, Let, Op, RangeConstraint, RowConstraint, Shift, Var, pretty_module

Atom: TypeAlias = int | str
SExpr: TypeAlias = Atom | tuple["SExpr", ...]


@dataclass(frozen=True)
class FunctionDef:
    params: tuple[str, ...]
    body: SExpr


@dataclass(frozen=True)
class Env:
    constants: dict[str, Expr]
    functions: dict[str, FunctionDef]
    bindings: dict[str, Expr]

    @staticmethod
    def empty() -> "Env":
        return Env(constants={}, functions={}, bindings={})

    def with_binding(self, name: str, value: Expr) -> "Env":
        return replace(self, bindings=self.bindings | {name: value})

    def with_bindings(self, bindings: dict[str, Expr]) -> "Env":
        return replace(self, bindings=self.bindings | bindings)

    def with_constant(self, name: str, value: Expr) -> "Env":
        return replace(self, constants=self.constants | {name: value})

    def with_function(self, name: str, definition: FunctionDef) -> "Env":
        return replace(self, functions=self.functions | {name: definition})


class ParseError(ValueError):
    pass


class ElaborationError(ValueError):
    pass


def _tokenize(source: str) -> list[str]:
    tokens: list[str] = []
    i = 0
    while i < len(source):
        c = source[i]
        if c.isspace():
            i += 1
            continue
        if c == ";":
            while i < len(source) and source[i] != "\n":
                i += 1
            continue
        if c in "()":
            tokens.append(c)
            i += 1
            continue
        if c == '"':
            start = i
            i += 1
            escaped = False
            while i < len(source):
                if escaped:
                    escaped = False
                elif source[i] == "\\":
                    escaped = True
                elif source[i] == '"':
                    i += 1
                    break
                i += 1
            else:
                raise ParseError("unterminated string literal")
            tokens.append(source[start:i])
            continue
        start = i
        while i < len(source) and not source[i].isspace() and source[i] not in "();":
            i += 1
        tokens.append(source[start:i])
    return tokens


def _atom(token: str) -> Atom:
    if token.startswith('"') and token.endswith('"'):
        return token[1:-1]
    if token.startswith(("0x", "-0x", "+0x")):
        return int(token, 16)
    try:
        return int(token)
    except ValueError:
        return token


def _parse_one(tokens: list[str], pos: int) -> tuple[SExpr, int]:
    if pos >= len(tokens):
        raise ParseError("unexpected end of input")
    token = tokens[pos]
    if token == "(":
        items: list[SExpr] = []
        pos += 1
        while pos < len(tokens) and tokens[pos] != ")":
            item, pos = _parse_one(tokens, pos)
            items.append(item)
        if pos >= len(tokens):
            raise ParseError("missing ')'")
        return tuple(items), pos + 1
    if token == ")":
        raise ParseError("unexpected ')'")
    return _atom(token), pos + 1


def parse_forms(source: str) -> tuple[SExpr, ...]:
    tokens = _tokenize(source)
    forms: list[SExpr] = []
    pos = 0
    while pos < len(tokens):
        form, pos = _parse_one(tokens, pos)
        forms.append(form)
    return tuple(forms)


def parse_form(source: str) -> SExpr:
    forms = parse_forms(source)
    if len(forms) != 1:
        raise ParseError(f"expected exactly one form, got {len(forms)}")
    return forms[0]


def parse_expr(source: str, env: Env | None = None) -> Expr:
    return elaborate_expr(parse_form(source), env or Env.empty())


def _name(value: SExpr, context: str) -> str:
    if not isinstance(value, str):
        raise ElaborationError(f"{context} must be a symbol, got {value!r}")
    return value


def _int_value(expr: Expr, context: str) -> int:
    if not isinstance(expr, Const) or not isinstance(expr.value, int) or isinstance(expr.value, bool):
        raise ElaborationError(f"{context} must elaborate to an integer constant, got {expr!r}")
    return expr.value


def _call_name(name: str) -> str:
    return {
        "=": "eq!",
        "!=": "neq!",
        "and": "and!",
        "&": "and!",
        "or": "or!",
        "|": "or!",
        "not": "not!",
        "=>": "==>",
        "ite": "ite!",
        "div": "/",
        "mod": "%",
    }.get(name, name)


def elaborate_expr(form: SExpr, env: Env | None = None) -> Expr:
    env = env or Env.empty()
    match form:
        case bool(value):
            return Const(value)
        case int(value):
            return Const(value)
        case "true":
            return Const(True)
        case "false":
            return Const(False)
        case str(name):
            if name in env.bindings:
                return env.bindings[name]
            if name in env.constants:
                return env.constants[name]
            return Var(name)
        case ():
            raise ElaborationError("empty expression form")
        case ("let", bindings_form, body):
            return _elaborate_let(bindings_form, body, env)
        case ("if", condition, body):
            return _make_op("==>", (elaborate_expr(condition, env), elaborate_expr(body, env)))
        case ("if", condition, then_body, else_body):
            return _make_op("ite!", (elaborate_expr(condition, env), elaborate_expr(then_body, env), elaborate_expr(else_body, env)))
        case ("shift", base, offset):
            base_expr = elaborate_expr(base, env)
            if not isinstance(base_expr, Var):
                raise ElaborationError(f"shift base must be a variable, got {base_expr!r}")
            return Shift(base_expr, _int_value(elaborate_expr(offset, env), "shift offset"))
        case ("for", reducer, domains, body):
            return _elaborate_for(_name(reducer, "for reducer"), domains, body, env)
        case (str(name), *args) if name in env.functions:
            return _elaborate_function_call(name, tuple(args), env)
        case (str(name), *args):
            return _make_op(_call_name(name), tuple(elaborate_expr(arg, env) for arg in args))
        case _:
            raise ElaborationError(f"unsupported expression form: {form!r}")


def _elaborate_let(bindings_form: SExpr, body: SExpr, env: Env) -> Expr:
    if not isinstance(bindings_form, tuple):
        raise ElaborationError("let bindings must be a list")
    bindings: list[Binding] = []
    body_bindings: dict[str, Expr] = {}
    value_env = env
    for binding_form in bindings_form:
        match binding_form:
            case (str(name), value):
                value_expr = elaborate_expr(value, value_env)
                bindings.append(Binding(name, value_expr))
                body_bindings[name] = Var(name)
                value_env = value_env.with_binding(name, Var(name))
            case _:
                raise ElaborationError(f"invalid let binding: {binding_form!r}")
    return Let(tuple(bindings), elaborate_expr(body, env.with_bindings(body_bindings)))


def _elaborate_for(reducer: str, domains: SExpr, body: SExpr, env: Env) -> Expr:
    if not isinstance(domains, tuple):
        raise ElaborationError("for domains must be a list")
    reducer_name, identity = _for_reducer(reducer)

    domain_specs: list[tuple[str, int, int]] = []
    for domain in domains:
        match domain:
            case (str(var), start, end):
                start_int = _int_value(elaborate_expr(start, env), "for lower bound")
                end_int = _int_value(elaborate_expr(end, env), "for upper bound")
                domain_specs.append((var, start_int, end_int))
            case _:
                raise ElaborationError(f"invalid for domain: {domain!r}")

    terms: list[Expr] = []

    def expand(idx: int, loop_env: Env) -> None:
        if idx == len(domain_specs):
            terms.append(elaborate_expr(body, loop_env))
            return
        var, start, end = domain_specs[idx]
        step = 1 if start <= end else -1
        for value in range(start, end + step, step):
            expand(idx + 1, loop_env.with_binding(var, Const(value)))

    expand(0, env)
    if not terms:
        return identity
    if len(terms) == 1:
        return terms[0]
    return _make_op(reducer_name, tuple(terms))


def _make_op(name: str, args: tuple[Expr, ...]) -> Expr:
    int_values = [arg.value for arg in args if isinstance(arg, Const) and isinstance(arg.value, int) and not isinstance(arg.value, bool)]
    if len(int_values) == len(args):
        match name, int_values:
            case "+", []:
                return Const(0)
            case "+", values:
                return Const(sum(values))
            case "*", []:
                return Const(1)
            case "*", values:
                product = 1
                for value in values:
                    product *= value
                return Const(product)
            case "-", [value]:
                return Const(-value)
            case "-", [head, *tail]:
                return Const(head - sum(tail))
            case "^", [base, exponent] if exponent >= 0:
                return Const(base**exponent)
            case "/", [left, right] if right != 0:
                return Const(left // right)
            case "%", [left, right] if right != 0:
                return Const(left % right)
    return Op(name, args)


def _for_reducer(reducer: str) -> tuple[str, Expr]:
    match reducer:
        case "+":
            return "+", Const(0)
        case "*":
            return "*", Const(1)
        case "&" | "and" | "and!":
            return "and!", Const(True)
        case "|" | "or" | "or!":
            return "or!", Const(False)
        case _:
            raise ElaborationError(f"unsupported for reducer: {reducer!r}")


def _elaborate_function_call(name: str, args: tuple[SExpr, ...], env: Env) -> Expr:
    definition = env.functions[name]
    if len(args) != len(definition.params):
        raise ElaborationError(f"{name} expects {len(definition.params)} argument(s), got {len(args)}")
    arg_exprs = tuple(elaborate_expr(arg, env) for arg in args)
    call_env = env.with_bindings(dict(zip(definition.params, arg_exprs, strict=True)))
    return elaborate_expr(definition.body, call_env)


def elaborate_toplevel_forms(forms: tuple[SExpr, ...], env: Env | None = None) -> tuple[Env, dict[str, Expr], tuple[AtsModule, ...]]:
    env = env or Env.empty()
    specs: dict[str, Expr] = {}
    modules: list[AtsModule] = []

    for form in forms:
        match form:
            case ("defconst", str(name), value):
                env = env.with_constant(name, elaborate_expr(value, env))
            case ("defn", str(name), tuple(params), body):
                env = env.with_function(name, FunctionDef(tuple(_name(param, "function parameter") for param in params), body))
            case ("defspec", str(name), body):
                specs[name] = elaborate_expr(body, env)
            case ("module", *_):
                modules.append(elaborate_module(form, env))
            case _:
                raise ElaborationError(f"unsupported top-level form: {form!r}")
    return env, specs, tuple(modules)


def parse_program(source: str, env: Env | None = None) -> tuple[Env, dict[str, Expr], tuple[AtsModule, ...]]:
    return elaborate_toplevel_forms(parse_forms(source), env)


def elaborate_module(form: SExpr, env: Env | None = None) -> AtsModule:
    env = env or Env.empty()
    match form:
        case ("module", str(name), *items):
            columns: list[Column] = []
            constraints: list[RowConstraint] = []
            local_env = env
            for item in items:
                match item:
                    case ("defconst", str(const_name), value):
                        local_env = local_env.with_constant(const_name, elaborate_expr(value, local_env))
                    case ("defn", str(fn_name), tuple(params), body):
                        local_env = local_env.with_function(fn_name, FunctionDef(tuple(_name(param, "function parameter") for param in params), body))
                    case ("column", *_):
                        columns.append(_elaborate_column(item))
                    case ("columns", *column_items):
                        columns.extend(_elaborate_column(column_item) for column_item in column_items)
                    case ("constraint", *_):
                        constraints.append(_elaborate_constraint(item, local_env))
                    case ("constraints", *constraint_items):
                        constraints.extend(_elaborate_constraint(constraint_item, local_env) for constraint_item in constraint_items)
                    case _:
                        raise ElaborationError(f"unsupported module item: {item!r}")
            return AtsModule(name=name, columns=tuple(columns), constraints=tuple(constraints))
        case _:
            raise ElaborationError(f"expected module form, got {form!r}")


def parse_module(source: str, env: Env | None = None) -> AtsModule:
    form = parse_form(source)
    return elaborate_module(form, env)


def module_to_scheme(module: AtsModule) -> str:
    return pretty_module(module) + "\n"


def _elaborate_column(form: SExpr) -> Column:
    match form:
        case ("column", str(name), *attrs) | (str(name), *attrs):
            annotation: ColumnAnnotation | None = None
            ranges: list[RangeConstraint] = []
            idx = 0
            while idx < len(attrs):
                attr = attrs[idx]
                match attr:
                    case ("annotation", str(annotation_name)):
                        annotation = ColumnAnnotation(annotation_name)
                    case ("range", lower, upper):
                        ranges.append(RangeConstraint(_none_or_int(lower), _none_or_int(upper)))
                    case str(annotation_name) if annotation_name.startswith(":"):
                        annotation = ColumnAnnotation(annotation_name)
                    case _:
                        raise ElaborationError(f"unsupported column attribute: {attr!r}")
                idx += 1
            return Column(name, annotation=annotation, ranges=tuple(ranges))
        case _:
            raise ElaborationError(f"invalid column form: {form!r}")


def _none_or_int(value: SExpr) -> int | None:
    if value == "none":
        return None
    if isinstance(value, int):
        return value
    raise ElaborationError(f"range bound must be an integer or none, got {value!r}")


def _elaborate_constraint(form: SExpr, env: Env) -> RowConstraint:
    match form:
        case ("constraint", str(name), *items):
            return _constraint_from_items(name, tuple(items), env)
        case ("constraint", *items):
            return _constraint_from_items(None, tuple(items), env)
        case (str(name), *items):
            return _constraint_from_items(name, tuple(items), env)
        case _:
            raise ElaborationError(f"invalid constraint form: {form!r}")


def _constraint_from_items(name: str | None, items: tuple[SExpr, ...], env: Env) -> RowConstraint:
    domain = ConstraintDomain.ALL_ROWS
    guard: Expr | None = None
    body_forms: list[SExpr] = []
    for item in items:
        match item:
            case ("domain", str(domain_name)):
                domain = ConstraintDomain(domain_name)
            case ("guard", guard_form):
                guard = elaborate_expr(guard_form, env)
            case _:
                body_forms.append(item)
    if not body_forms:
        raise ElaborationError("constraint requires a body")
    body = elaborate_expr(body_forms[0], env) if len(body_forms) == 1 else _make_op("and!", tuple(elaborate_expr(item, env) for item in body_forms))
    return RowConstraint(body=body, domain=domain, guard=guard, name=name)


__all__ = [
    "ElaborationError",
    "Env",
    "FunctionDef",
    "ParseError",
    "elaborate_expr",
    "elaborate_module",
    "elaborate_toplevel_forms",
    "parse_expr",
    "parse_form",
    "parse_forms",
    "parse_module",
    "parse_program",
    "module_to_scheme",
]
