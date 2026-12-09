import ast

import pytest

from agentready.context import build_context
from agentready.gates.api import ApiGate, _breakage, public_api
from agentready.models import Policy
from tests.support import MemoryProvider, audit_context, run_gate

MOVED = "removes, renames or moves parameter `{}`"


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
        ("(a, b)", "(*args, **kwargs)", None),
        ("(a, b)", "(a, *args)", "removes, renames or moves parameter `b`"),
        ("(dim, unit=None)", "(coord=None, unit=None, *, dim=None)", None),
        (
            "(dim, unit=None)",
            "(coord=None, dim=None, unit=None)",
            "removes, renames or moves parameter `dim`",
        ),
        ("(a, *, k=1)", "(a, **kwargs)", None),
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


@pytest.mark.parametrize(
    "case",
    [
        # 20250503_patchpilot-v1.1-o4-mini on django__django-12741:
        # execute_sql_flush(self, *args, **kwargs)
        "api_varargs_kwargs",
        # pydata__xarray-3993 (gold): integrate(coord=None, datetime_unit=None, *, dim=None)
        "api_rename_shim",
        # django__django-12276 (gold): ClearableFileInput drops an override FileInput defines.
        "api_override_removed",
        # django__django-16032 (gold): Query.has_select_fields becomes a class attribute.
        "api_property_to_attribute",
    ],
)
def test_changes_that_keep_old_calls_working_pass(case: str) -> None:
    assert ApiGate().evaluate(audit_context(case), Policy.load()).status == "pass"


@pytest.mark.parametrize(
    ("case", "message"),
    [
        # 20240628_autocoderover-v20240620 on scikit-learn__scikit-learn-13496 inserts warm_start
        # before n_jobs.
        (
            "api_inserted_param",
            "IsolationForest.__init__: removes, renames or moves parameter `n_jobs`",
        ),
        # 20241213_devlo on pydata__xarray-3993: old positional datetime_unit now binds to dim.
        ("api_moved_param", "DataArray.integrate: " + MOVED.format("dim")),
    ],
)
def test_real_breaks_are_still_flagged(case: str, message: str) -> None:
    result = ApiGate().evaluate(audit_context(case), Policy.load())
    assert [f.message for f in result.findings] == [message]


def test_staticmethod_and_classmethod_are_interchangeable() -> None:
    old = public_api(ast.parse("class C:\n    @staticmethod\n    def m(a): pass\n"))["C.m"]
    new = public_api(ast.parse("class C:\n    @classmethod\n    def m(cls, a): pass\n"))["C.m"]
    assert _breakage(old, new) is None


def test_removing_an_override_of_an_external_base_still_warns() -> None:
    pre = "from lib import Base\n\n\nclass C(Base):\n    def m(self):\n        return 1\n"
    post = "from lib import Base\n\n\nclass C(Base):\n    pass\n"
    text = "--- a/pkg/m.py\n+++ b/pkg/m.py\n@@ -4,3 +4,2 @@\n class C(Base):\n"
    text += "-    def m(self):\n-        return 1\n+    pass\n"
    ctx = build_context(text, MemoryProvider({"pkg/m.py": pre.encode()}))
    assert ctx.files[0].post == post
    assert (
        ApiGate().evaluate(ctx, Policy.load()).findings[0].message == "C.m: removes public method"
    )
