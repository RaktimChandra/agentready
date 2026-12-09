"""AR-API: the patch should not break the public interface callers rely on.

Public means a top-level function or class, or a method of a public class, whose name has no
leading underscore (dunders such as `__init__` are public), in a module whose path has no private
component. Only *breaking* changes count: removing a symbol or parameter, renaming or reordering
parameters, making an optional parameter required, adding a required one, dropping `*args` or
`**kwargs`, or turning a method into a property. Adding an optional parameter is how APIs grow and
is not flagged. A change is excused when the reference patch makes the same change.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TypeGuard

from agentready.gates.base import Gate
from agentready.models import FileChange, GateResult, PatchContext, Policy
from agentready.pysource import parse_module

_IGNORED_DECORATORS = frozenset({"overload", "setter", "deleter"})


@dataclass(frozen=True, slots=True)
class Signature:
    kind: str
    positional: tuple[tuple[str, bool], ...] = ()
    keyword_only: tuple[tuple[str, bool], ...] = ()
    varargs: bool = False
    varkw: bool = False
    line: int = 0

    def render(self) -> str:
        if self.kind == "class":
            return "class"
        parts = [name + ("=..." if default else "") for name, default in self.positional]
        if self.varargs:
            parts.append("*args")
        elif self.keyword_only:
            parts.append("*")
        parts += [name + ("=..." if default else "") for name, default in self.keyword_only]
        if self.varkw:
            parts.append("**kwargs")
        prefix = "" if self.kind in ("function", "method") else f"@{self.kind} "
        return f"{prefix}({', '.join(parts)})"


@dataclass(frozen=True, slots=True)
class ApiBreak:
    path: str
    symbol: str
    reason: str
    after: str
    line: int | None


class ApiGate(Gate):
    id = "AR-API"
    title = "Public API intact"
    kind = "soft"
    description = (
        "Warns when a public function, class or method disappears or its signature changes "
        "incompatibly, unless the reference patch makes the same change."
    )

    def run(self, ctx: PatchContext, policy: Policy) -> GateResult:
        excused = {(b.path, b.symbol, b.after) for b in api_breaks(ctx.reference)}
        breaks = [b for b in api_breaks(ctx) if (b.path, b.symbol, b.after) not in excused]
        findings = [self.finding("warn", f"{b.symbol}: {b.reason}", b.path, b.line) for b in breaks]
        return self.result(findings, {"public_api_changes": float(len(breaks))})


def api_breaks(ctx: PatchContext | None) -> list[ApiBreak]:
    """Breaking public-API changes in the patch (memoised, like the complexity deltas)."""
    if ctx is None:
        return []
    return ctx.memo("api_breaks", lambda: _api_breaks(ctx))


def _api_breaks(ctx: PatchContext) -> list[ApiBreak]:
    breaks: list[ApiBreak] = []
    for change in ctx.files:
        if not _is_public_module(change) or change.pre is None:
            continue
        pre_tree = parse_module(change.pre)
        post_tree = parse_module(change.post) if change.post is not None else ast.Module([], [])
        if pre_tree is None or post_tree is None:
            continue
        before, after = public_api(pre_tree), public_api(post_tree)
        for symbol, old in before.items():
            new = after.get(symbol)
            reason = _breakage(old, new)
            if reason is None or (new is None and _owner_removed(symbol, before, after)):
                continue
            rendered = new.render() if new else "removed"
            line = _post_line(symbol, after)
            breaks.append(ApiBreak(change.pre_path, symbol, reason, rendered, line))
    return breaks


def _post_line(symbol: str, after: dict[str, Signature]) -> int | None:
    """Where to point in the post-image: the symbol itself, else the class it belonged to."""
    for name in (symbol, symbol.rpartition(".")[0]):
        if name in after:
            return after[name].line
    return None


def _is_public_module(change: FileChange) -> bool:
    if not change.is_python or change.is_test:
        return False
    parts = PurePosixPath(change.pre_path).with_suffix("").parts
    return all(_is_public(part) for part in parts)


def _is_public(name: str) -> bool:
    return not name.startswith("_") or (name.startswith("__") and name.endswith("__"))


def _owner_removed(symbol: str, before: dict[str, Signature], after: dict[str, Signature]) -> bool:
    """A method of a removed class is covered by the class's own finding."""
    owner = symbol.rpartition(".")[0]
    return bool(owner) and owner in before and owner not in after


def public_api(tree: ast.Module) -> dict[str, Signature]:
    """Public top-level functions and classes, and the public methods of public classes."""
    api: dict[str, Signature] = {}
    for node in tree.body:
        if _defines_api(node):
            api[node.name] = _signature(node, in_class=False)
        elif isinstance(node, ast.ClassDef) and _is_public(node.name):
            api[node.name] = Signature("class", line=node.lineno)
            for item in node.body:
                if _defines_api(item):
                    api[f"{node.name}.{item.name}"] = _signature(item, in_class=True)
    return api


def _defines_api(node: ast.stmt) -> TypeGuard[ast.FunctionDef | ast.AsyncFunctionDef]:
    """A public def; overload stubs and property setters/deleters do not define a signature."""
    return (
        isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and _is_public(node.name)
        and not any(_decorator_name(d) in _IGNORED_DECORATORS for d in node.decorator_list)
    )


def _decorator_name(node: ast.expr) -> str:
    target = node.func if isinstance(node, ast.Call) else node
    if isinstance(target, ast.Name):
        return target.id
    return target.attr if isinstance(target, ast.Attribute) else ""


def _signature(node: ast.FunctionDef | ast.AsyncFunctionDef, *, in_class: bool) -> Signature:
    decorators = {_decorator_name(d) for d in node.decorator_list}
    kind = "function"
    if in_class:
        kind = next(
            (k for k in ("staticmethod", "classmethod", "property") if k in decorators), "method"
        )
    args = node.args
    positional = [*args.posonlyargs, *args.args]
    if kind in ("method", "classmethod", "property") and positional:
        positional = positional[1:]  # self / cls is supplied by Python, not by callers
    first_default = len(positional) - len(args.defaults)
    return Signature(
        kind=kind,
        positional=tuple((a.arg, i >= first_default) for i, a in enumerate(positional)),
        keyword_only=tuple(
            (a.arg, d is not None) for a, d in zip(args.kwonlyargs, args.kw_defaults, strict=True)
        ),
        varargs=args.vararg is not None,
        varkw=args.kwarg is not None,
        line=node.lineno,
    )


def _breakage(old: Signature, new: Signature | None) -> str | None:
    """Why `new` breaks callers of `old`, or `None` if every old call still works."""
    if new is None:
        noun = old.kind if old.kind in ("class", "function") else "method"
        return f"removes public {noun}"
    if old.kind != new.kind:
        return f"changes from {old.kind} to {new.kind}"
    for index, (name, had_default) in enumerate(old.positional):
        if index >= len(new.positional) or new.positional[index][0] != name:
            return f"removes, renames or moves parameter `{name}`"
        if had_default and not new.positional[index][1]:
            return f"makes parameter `{name}` required"
    for name, has_default in new.positional[len(old.positional) :]:
        if not has_default:
            return f"adds required parameter `{name}`"
    old_keywords = dict(old.keyword_only)
    new_keywords = dict(new.keyword_only)
    for name, had_default in old_keywords.items():
        if name not in new_keywords:
            return f"removes keyword parameter `{name}`"
        if had_default and not new_keywords[name]:
            return f"makes parameter `{name}` required"
    for name, has_default in new_keywords.items():
        if name not in old_keywords and not has_default:
            return f"adds required keyword parameter `{name}`"
    if old.varargs and not new.varargs:
        return "drops *args"
    if old.varkw and not new.varkw:
        return "drops **kwargs"
    return None
