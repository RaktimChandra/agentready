"""AR-DEBUG: no stray prints or debugger hooks in non-test code.

Python files are inspected through the AST, so `print(` inside a docstring or doctest is not a
finding; a regex stands in only when the post-image does not parse. Prints are allowed in files
that already printed before the patch: there, printing is the module's job.
"""

from __future__ import annotations

import ast
import re

from agentready.gates.base import Gate
from agentready.gates.scratch import scratch_paths
from agentready.models import FileChange, Finding, GateResult, PatchContext, Policy
from agentready.pysource import parse_module

_PRINTERS = frozenset({"print", "pprint"})
_DEBUGGERS = frozenset({"pdb", "ipdb", "pudb"})
_JS_SUFFIXES = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")
_PRINT_TEXT = re.compile(r"(?<![\w.])p?print\(")
_DEBUGGER_TEXT = re.compile(
    r"\bbreakpoint\(\)|\.set_trace\(|^\s*(?:import|from)\s+(?:i?pdb|pudb)\b|\bipdb\b"
)
_CONSOLE_LOG = re.compile(r"\bconsole\.log\(")


class DebugGate(Gate):
    id = "AR-DEBUG"
    title = "No debug leftovers"
    kind = "hard"
    description = (
        "Fails when added non-test code calls print/pprint (in files that did not print before), "
        "breakpoint(), pdb/ipdb, or console.log."
    )

    def run(self, ctx: PatchContext, policy: Policy) -> GateResult:
        findings: list[Finding] = []
        scratch = scratch_paths(ctx, policy)
        for change in ctx.files:
            if change.is_test or not change.added_lines or change.path in scratch:
                continue
            if change.is_python:
                hits = _python_hits(change)
            elif change.path.endswith(_JS_SUFFIXES):
                hits = [
                    (n, "console.log")
                    for n, text in change.added_lines
                    if _CONSOLE_LOG.search(text)
                ]
            else:
                continue
            findings += [self.finding("block", f"adds {what}", change.path, n) for n, what in hits]
        return self.result(findings, {"debug_statements": float(len(findings))})


def _python_hits(change: FileChange) -> list[tuple[int, str]]:
    added = {number for number, _ in change.added_lines}
    allow_print = change.pre is not None and _prints(change.pre)
    tree = parse_module(change.post) if change.post is not None else None
    if tree is None:
        return _textual_hits(change, allow_print)
    hits = {
        (line, what)
        for line, is_print, what in _debug_nodes(tree)
        if line in added and not (allow_print and is_print)
    }
    return sorted(hits)


def _debug_nodes(tree: ast.Module) -> list[tuple[int, bool, str]]:
    """(line, is it a print, description) for every print call and debugger hook in the tree."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = _name(node.func)
            if _is_print(node):
                found.append((node.lineno, True, f"{name}() call"))
            elif name in {"breakpoint", "set_trace"}:
                found.append((node.lineno, False, f"debugger hook {name}()"))
        elif isinstance(node, ast.Import | ast.ImportFrom):
            modules = [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom) and node.module:
                modules.append(node.module)
            if any(module.split(".")[0] in _DEBUGGERS for module in modules):
                found.append((node.lineno, False, "debugger import"))
    return found


def _prints(source: str) -> bool:
    tree = parse_module(source)
    if tree is None:
        return bool(_PRINT_TEXT.search(source))
    return any(isinstance(node, ast.Call) and _is_print(node) for node in ast.walk(tree))


def _is_print(call: ast.Call) -> bool:
    """`print(...)`, `pprint(...)` or `pprint.pprint(...)`, but not a method such as `doc.print`."""
    func = call.func
    if isinstance(func, ast.Name):
        return func.id in _PRINTERS
    return isinstance(func, ast.Attribute) and _name(func.value) == "pprint"


def _textual_hits(change: FileChange, allow_print: bool) -> list[tuple[int, str]]:
    hits = []
    for number, text in change.added_lines:
        code = text.split("#", 1)[0]
        if _DEBUGGER_TEXT.search(code):
            hits.append((number, "debugger hook"))
        elif not allow_print and _PRINT_TEXT.search(code):
            hits.append((number, "print() call"))
    return hits


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""
