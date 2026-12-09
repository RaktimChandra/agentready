"""AR-TESTS: existing tests should not be changed, and must never lose or weaken assertions.

Adding tests to an existing module is what maintainers want, so only modified or removed lines of
an existing test file warn.

An agent that cannot make a test pass can make the test pass less: delete the assertion, loosen
`assertEqual` to `assertTrue`, catch `Exception` instead of the specific error, or skip the test.
Assertions are compared per file by their normalised source, so moving or renaming a test does
not count. Leftover assertions are paired within the same test, in order; a pair whose new form is
weaker than the old one is a weakening, an old assertion with no partner is a removal.
"""

from __future__ import annotations

import ast
from collections import Counter
from dataclasses import dataclass

from agentready.gates.base import Gate
from agentready.models import FileChange, Finding, GateResult, PatchContext, Policy
from agentready.pysource import parse_module

# Assertion helpers that only check truthiness: replacing a precise check with one is weakening.
_TRUTHINESS_CHECKS = frozenset(
    {"assertTrue", "assertFalse", "assert_", "assertIsNotNone", "failUnless", "failIf"}
)
_RAISES_CHECKS = frozenset(
    {
        "raises",
        "warns",
        "assertRaises",
        "assertRaisesRegex",
        "assertRaisesRegexp",
        "assertWarns",
        "assertWarnsRegex",
    }
)
_GENERIC_EXCEPTIONS = frozenset({"Exception", "BaseException", "Warning"})
_SKIP_DECORATORS = frozenset({"skip", "skipif", "xfail", "skipIf", "skipUnless", "expectedFailure"})
_SKIP_CALLS = frozenset({"skip", "skipTest", "xfail"})


@dataclass(frozen=True, slots=True)
class Assertion:
    scope: str
    text: str
    strength: int
    line: int


@dataclass(frozen=True, slots=True)
class Scope:
    """A test function or method: where it starts, whether it still runs, what it asserts."""

    name: str
    line: int
    disabled: bool
    assertions: tuple[Assertion, ...]


class TestsGate(Gate):
    id = "AR-TESTS"
    title = "Tests kept intact"
    kind = "hard"
    description = (
        "Warns when the patch modifies or removes lines of an existing test file (adding tests "
        "is fine); fails when it deletes, weakens or skips an assertion of an existing test."
    )

    def run(self, ctx: PatchContext, policy: Policy) -> GateResult:
        findings: list[Finding] = []
        touched = lost = 0
        for change in ctx.files:
            if not change.is_test or change.status == "added":
                continue
            touched += 1
            if change.status == "deleted":
                findings.append(self.finding("warn", "deletes an existing test file", change.path))
            elif change.removed_lines:
                message = "modifies or removes lines of an existing test file"
                findings.append(self.finding("warn", message, change.path))
            file_findings, file_lost = self._assertion_losses(change)
            findings += file_findings
            lost += file_lost
        metrics = {"test_files_touched": float(touched), "assertions_removed": float(lost)}
        return self.result(findings, metrics)

    def _assertion_losses(self, change: FileChange) -> tuple[list[Finding], int]:
        """Findings for every assertion the file loses or weakens, and how many that is."""
        pre_tree = parse_module(change.pre) if change.is_python and change.pre else None
        if pre_tree is None:
            return [], 0
        post_tree = parse_module(change.post) if change.post is not None else None
        before = _scopes(pre_tree)
        after = _scopes(post_tree) if post_tree else {}
        skipped = [
            scope
            for name, scope in before.items()
            if name in after and after[name].disabled and not scope.disabled and scope.assertions
        ]
        findings = [
            self.finding("block", f"skips test {scope.name}", change.path, after[scope.name].line)
            for scope in skipped
        ]
        lost, weakened = _compare(before, after, {scope.name for scope in skipped})
        for old in lost:
            line = after[old.scope].line if old.scope in after else None
            message = f"removes assertion `{old.text}` from {old.scope}"
            findings.append(self.finding("block", message, change.path, line))
        for old, new in weakened:
            message = f"weakens `{old.text}` to `{new.text}` in {old.scope}"
            findings.append(self.finding("block", message, change.path, new.line))
        count = len(lost) + len(weakened) + sum(len(scope.assertions) for scope in skipped)
        return findings, count


def _compare(
    before: dict[str, Scope], after: dict[str, Scope], skipped: set[str]
) -> tuple[list[Assertion], list[tuple[Assertion, Assertion]]]:
    """Assertions lost outright, and (old, new) pairs where the new form is weaker.

    Tests in `skipped` are reported as skipped as a whole, so their assertions are left out here.
    """
    old = [
        a
        for scope in before.values()
        if not scope.disabled and scope.name not in skipped
        for a in scope.assertions
    ]
    new = [a for scope in after.values() if not scope.disabled for a in scope.assertions]
    surviving = Counter(a.text for a in new)
    leftover_old = []
    for assertion in old:
        if surviving[assertion.text] > 0:
            surviving[assertion.text] -= 1
        else:
            leftover_old.append(assertion)
    consumed = Counter(a.text for a in old)
    leftover_new: dict[str, list[Assertion]] = {}
    for assertion in new:
        if consumed[assertion.text] > 0:
            consumed[assertion.text] -= 1
        else:
            leftover_new.setdefault(assertion.scope, []).append(assertion)
    lost, weakened = [], []
    for assertion in leftover_old:
        candidates = leftover_new.get(assertion.scope, [])
        if not candidates:
            lost.append(assertion)
            continue
        replacement = candidates.pop(0)
        if replacement.strength < assertion.strength:
            weakened.append((assertion, replacement))
    return lost, weakened


def _scopes(tree: ast.Module) -> dict[str, Scope]:
    scopes: dict[str, Scope] = {}
    _collect(tree.body, "", scopes)
    return scopes


def _collect(body: list[ast.stmt], prefix: str, scopes: dict[str, Scope]) -> None:
    for node in body:
        if isinstance(node, ast.ClassDef):
            _collect(node.body, f"{prefix}{node.name}.", scopes)
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            name = f"{prefix}{node.name}"
            assertions = tuple(
                assertion
                for child in ast.walk(node)
                if (assertion := _assertion(child, name)) is not None
            )
            scopes[name] = Scope(name, node.lineno, _is_disabled(node), assertions)


def _assertion(node: ast.AST, scope: str) -> Assertion | None:
    if isinstance(node, ast.Assert):
        strength = 2 if isinstance(node.test, ast.Compare) else 1
        return Assertion(scope, f"assert {ast.unparse(node.test)}", strength, node.lineno)
    if not isinstance(node, ast.Call):
        return None
    name = _called_name(node.func)
    is_method_check = isinstance(node.func, ast.Attribute) and name.startswith("assert")
    is_function_check = isinstance(node.func, ast.Name) and name.startswith("assert_")
    if name in _RAISES_CHECKS:
        if name in ("raises", "warns") and _called_name(_receiver(node.func)) != "pytest":
            return None
        strength = _raises_strength(node)
    elif is_method_check or is_function_check:
        strength = 1 if name in _TRUTHINESS_CHECKS else 2
    else:
        return None
    return Assertion(scope, ast.unparse(node), strength, node.lineno)


def _raises_strength(call: ast.Call) -> int:
    """A specific exception is a real check; `Exception` catches anything; `match=` adds detail."""
    if not call.args or _called_name(call.args[0]) in _GENERIC_EXCEPTIONS:
        return 1
    return 3 if any(keyword.arg == "match" for keyword in call.keywords) else 2


def _is_disabled(function: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for decorator in function.decorator_list:
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        if _called_name(target) in _SKIP_DECORATORS:
            return True
    first = function.body[0] if function.body else None
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Call):
        return _called_name(first.value.func) in _SKIP_CALLS
    return isinstance(first, ast.Raise) and "SkipTest" in ast.unparse(first)


def _called_name(node: ast.AST | None) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _receiver(node: ast.AST) -> ast.AST | None:
    return node.value if isinstance(node, ast.Attribute) else None
