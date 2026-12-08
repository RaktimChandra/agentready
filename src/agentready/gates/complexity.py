"""AR-COMPLEXITY: touched functions should not become much harder to follow.

Radon measures cyclomatic complexity; the AST supplies qualified names and line spans, so a
function is "touched" when an added line falls inside it, and is compared with the function of the
same qualified name in the pre-image. A new function starts from a baseline of 1, the complexity
of straight-line code, so its delta counts the decision points the patch introduced.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import dataclass
from statistics import fmean

from radon.complexity import cc_visit_ast
from radon.metrics import mi_visit
from radon.visitors import Class

from agentready.gates.base import Gate
from agentready.models import FileChange, Finding, GateResult, PatchContext, Policy
from agentready.pysource import parse_module


@dataclass(frozen=True, slots=True)
class FunctionDelta:
    path: str
    name: str
    line: int
    before: int
    after: int

    @property
    def delta(self) -> int:
        return self.after - self.before


class ComplexityGate(Gate):
    id = "AR-COMPLEXITY"
    title = "Complexity in check"
    kind = "soft"
    description = (
        "Warns when a touched function gains more decision points than max(cc_abs, factor x the "
        "reference's largest increase), or crosses the complexity ceiling."
    )

    def run(self, ctx: PatchContext, policy: Policy) -> GateResult:
        deltas = function_deltas(ctx)
        largest = max((d.delta for d in deltas), default=0)
        reference = max((d.delta for d in function_deltas(ctx.reference)), default=0)
        allowed = policy.cc_abs
        if ctx.reference is not None:
            allowed = max(allowed, round(policy.cc_reference_factor * reference))
        findings: list[Finding] = []
        for d in deltas:
            if d.delta > allowed:
                message = f"{d.name}: complexity rises by {d.delta} ({d.before} to {d.after})"
                findings.append(
                    self.finding("warn", f"{message}, more than {allowed}", d.path, d.line)
                )
            elif d.before <= policy.cc_ceiling < d.after:
                message = (
                    f"{d.name}: complexity {d.after} crosses the ceiling of {policy.cc_ceiling}"
                )
                findings.append(self.finding("warn", message, d.path, d.line))
        metrics = {
            "cc_delta_max": float(largest),
            "cc_delta_sum": float(sum(d.delta for d in deltas)),
            "mi_delta": _maintainability_delta(ctx),
        }
        return self.result(findings, metrics)


def function_deltas(ctx: PatchContext | None) -> list[FunctionDelta]:
    """Complexity before and after for every function an added line falls in (memoised, as
    a shared reference context is measured once per batch rather than once per patch)."""
    if ctx is None:
        return []
    return ctx.memo("function_deltas", lambda: _function_deltas(ctx))


def _function_deltas(ctx: PatchContext) -> list[FunctionDelta]:
    deltas: list[FunctionDelta] = []
    for change in _sources(ctx):
        post_tree = parse_module(change.post or "")
        if post_tree is None:
            continue
        pre_tree = parse_module(change.pre) if change.pre is not None else None
        before = {name: cc for name, _, _, cc in _functions(pre_tree)} if pre_tree else {}
        added = sorted(line for line, _ in change.added_lines)
        for name, start, end, cc in _functions(post_tree):
            if any(start <= line <= end for line in added):
                deltas.append(FunctionDelta(change.path, name, start, before.get(name, 1), cc))
    return deltas


def _sources(ctx: PatchContext) -> Iterator[FileChange]:
    return (c for c in ctx.files if c.is_python and not c.is_test and c.post is not None)


def _functions(tree: ast.Module) -> list[tuple[str, int, int, int]]:
    """(qualified name, first line, last line, complexity) of every function, nested or not."""
    complexity = _complexity_by_line(tree)
    found = []
    for name, node in _named_functions(tree.body, ""):
        if node.lineno in complexity:
            end = node.end_lineno or node.lineno
            found.append((name, node.lineno, end, complexity[node.lineno]))
    return found


def _named_functions(
    body: list[ast.stmt], prefix: str
) -> Iterator[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]]:
    for node in body:
        if isinstance(node, ast.ClassDef):
            yield from _named_functions(node.body, f"{prefix}{node.name}.")
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield f"{prefix}{node.name}", node
            yield from _named_functions(node.body, f"{prefix}{node.name}.")


def _complexity_by_line(tree: ast.Module) -> dict[int, int]:
    """Radon's cyclomatic complexity of every function block, keyed by its `def` line."""
    by_line: dict[int, int] = {}
    pending = list(cc_visit_ast(tree))
    while pending:
        block = pending.pop()
        if isinstance(block, Class):
            pending += [*block.methods, *block.inner_classes]
        else:
            by_line[block.lineno] = block.complexity
            pending += block.closures
    return by_line


def _maintainability_delta(ctx: PatchContext) -> float:
    """Mean change in radon's maintainability index over modified non-test Python files."""
    changes = []
    for change in _sources(ctx):
        if change.pre is None or change.post is None:
            continue
        if parse_module(change.pre) is None or parse_module(change.post) is None:
            continue
        changes.append(mi_visit(change.post, True) - mi_visit(change.pre, True))
    return round(fmean(changes), 4) if changes else 0.0
