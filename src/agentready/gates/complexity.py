"""AR-COMPLEXITY: touched functions should not become much harder to follow.

Radon measures cyclomatic complexity and the maintainability index; the AST supplies qualified
names and line spans, so a function is "touched" when an added line falls inside it, and is
compared with the function of the same qualified name in the pre-image. A new function starts from
a baseline of 1, the complexity of straight-line code, so its delta counts the decision points the
patch introduced. Radon only ever sees touched functions: measuring whole modules costs up to a
second on files such as sympy's `numbers.py`, and the study runs this on 38,000 patches.
"""

from __future__ import annotations

import ast
import textwrap
import warnings
from collections.abc import Iterator
from dataclasses import dataclass
from statistics import fmean

from radon.complexity import cc_visit_ast
from radon.metrics import mi_visit

from agentready.gates.base import Gate
from agentready.models import FileChange, Finding, GateResult, PatchContext, Policy
from agentready.pysource import parse_module

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(frozen=True, slots=True)
class FunctionDelta:
    path: str
    name: str
    line: int
    before: int
    after: int
    mi_change: float | None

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
            "mi_delta": _mean_mi_change(deltas),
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
        previous = dict(_named_functions(pre_tree.body, "")) if pre_tree else {}
        added = [line for line, _ in change.added_lines]
        for name, node in _named_functions(post_tree.body, ""):
            end = node.end_lineno or node.lineno
            if not any(node.lineno <= line <= end for line in added):
                continue
            old = previous.get(name)
            mi_change = None
            if old is not None and change.pre is not None and change.post is not None:
                mi_after = _maintainability(change.post, node)
                mi_before = _maintainability(change.pre, old)
                if mi_after is not None and mi_before is not None:
                    mi_change = mi_after - mi_before
            before = _complexity(old) if old is not None else 1
            deltas.append(
                FunctionDelta(change.path, name, node.lineno, before, _complexity(node), mi_change)
            )
    return deltas


def _sources(ctx: PatchContext) -> Iterator[FileChange]:
    return (c for c in ctx.files if c.is_python and not c.is_test and c.post is not None)


def _named_functions(body: list[ast.stmt], prefix: str) -> Iterator[tuple[str, FunctionNode]]:
    for node in body:
        if isinstance(node, ast.ClassDef):
            yield from _named_functions(node.body, f"{prefix}{node.name}.")
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield f"{prefix}{node.name}", node
            yield from _named_functions(node.body, f"{prefix}{node.name}.")


def _complexity(node: FunctionNode) -> int:
    (block,) = cc_visit_ast(node)
    return int(block.complexity)


def _maintainability(source: str, node: FunctionNode) -> float | None:
    """Radon's maintainability index of one function's source.

    `None` when the dedented function does not parse on its own, which happens when a method
    holds a multi-line string whose continuation lines start in column 0.
    """
    lines = source.split("\n")[node.lineno - 1 : node.end_lineno]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # radon re-parses; old code has invalid escapes
        try:
            return float(mi_visit(textwrap.dedent("\n".join(lines)), True))
        except SyntaxError:
            return None


def _mean_mi_change(deltas: list[FunctionDelta]) -> float:
    """Mean maintainability-index change over touched functions that existed before."""
    changes = [d.mi_change for d in deltas if d.mi_change is not None]
    return round(fmean(changes), 4) if changes else 0.0
