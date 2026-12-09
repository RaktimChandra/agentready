import ast

import pytest

from agentready.gates.api import _breakage, public_api
from tests.support import run_gate


def test_new_required_parameter_warns() -> None:
    result = run_gate("AR-API", "api_required_param")
    assert result.status == "warn"
    (finding,) = result.findings
    assert (finding.message, finding.line) == ("add: adds required parameter `c`", 6)


def test_reference_making_the_same_change_excuses_it() -> None:
    result = run_gate("AR-API", "api_required_param", reference="reference_required_param")
    assert result.status == "pass"


def test_removed_method_points_at_its_class() -> None:
    (finding,) = run_gate("AR-API", "api_removed_method").findings
    assert (finding.message, finding.line) == ("Store.path: removes public method", 18)


@pytest.mark.parametrize("case", ["api_optional_param", "api_private_changes", "clean"])
def test_compatible_and_private_changes_pass(case: str) -> None:
    result = run_gate("AR-API", case)
    assert result.status == "pass"
    assert result.metrics == {"public_api_changes": 0}


def signature_change(before: str, after: str) -> str | None:
    old = public_api(ast.parse(f"def f{before}: pass"))["f"]
    new = public_api(ast.parse(f"def f{after}: pass"))["f"]
    return _breakage(old, new)


@pytest.mark.parametrize(
    ("before", "after", "reason"),
    [
        ("(a, b)", "(a, b, c=1)", None),
        ("(a, b=1)", "(a, b=2)", None),
        ("(a, *, k=1)", "(a, *, k=1, j=2)", None),
        ("(a)", "(a, *args, **kwargs)", None),
        ("(a, b)", "(b, a)", "removes, renames or moves parameter `a`"),
        ("(a, b=1)", "(a, b)", "makes parameter `b` required"),
        ("(a, *, k)", "(a)", "removes keyword parameter `k`"),
        ("(a, *, k=1)", "(a, *, k)", "makes parameter `k` required"),
        ("(a)", "(a, *, k)", "adds required keyword parameter `k`"),
        ("(*args)", "()", "drops *args"),
        ("(**kwargs)", "()", "drops **kwargs"),
    ],
)
def test_signature_compatibility(before: str, after: str, reason: str | None) -> None:
    assert signature_change(before, after) == reason


def test_public_api_shape() -> None:
    source = (
        "def f(a): pass\n"
        "def _private(): pass\n"
        "class C:\n"
        "    def __init__(self, x): pass\n"
        "    def _hidden(self): pass\n"
        "    @property\n"
        "    def value(self): pass\n"
        "    @value.setter\n"
        "    def value(self, v): pass\n"
        "    @staticmethod\n"
        "    def make(a, b=1): pass\n"
        "class _Hidden:\n"
        "    def visible(self): pass\n"
    )
    api = {name: sig.render() for name, sig in public_api(ast.parse(source)).items()}
    assert api == {
        "f": "(a)",
        "C": "class",
        "C.__init__": "(x)",
        "C.value": "@property ()",
        "C.make": "@staticmethod (a, b=...)",
    }


def test_turning_a_method_into_a_property_breaks_callers() -> None:
    old = public_api(ast.parse("class C:\n    def size(self): pass\n"))["C.size"]
    new = public_api(ast.parse("class C:\n    @property\n    def size(self): pass\n"))["C.size"]
    assert _breakage(old, new) == "changes from method to property"
