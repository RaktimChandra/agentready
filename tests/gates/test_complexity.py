from agentready.context import build_context
from agentready.gates.complexity import ComplexityGate
from agentready.models import Policy
from tests.support import MemoryProvider, audit_context, run_gate


def test_small_changes_pass_and_report_metrics() -> None:
    result = run_gate("AR-COMPLEXITY", "clean")
    assert result.status == "pass"
    assert result.metrics["cc_delta_max"] == 0
    assert result.metrics["mi_delta"] < 0


def test_large_increase_warns() -> None:
    result = run_gate("AR-COMPLEXITY", "complexity_branches")
    assert result.status == "warn"
    (finding,) = result.findings
    assert finding.message == "clamp: complexity rises by 8 (3 to 11), more than 5"
    assert (finding.path, finding.line) == ("pkg/core.py", 10)
    assert result.metrics["cc_delta_max"] == result.metrics["cc_delta_sum"] == 8


def test_reference_raises_the_allowance() -> None:
    result = run_gate("AR-COMPLEXITY", "complexity_branches", reference="complexity_branches")
    assert result.status == "pass"


def test_crossing_the_ceiling_warns_even_when_the_increase_is_allowed() -> None:
    result = run_gate("AR-COMPLEXITY", "complexity_ceiling", reference="complexity_branches")
    assert [f.message for f in result.findings] == [
        "clamp: complexity 19 crosses the ceiling of 15"
    ]


def test_new_functions_do_not_count_toward_the_increase() -> None:
    result = run_gate("AR-COMPLEXITY", "churn_large")
    assert result.status == "pass"
    assert result.metrics["cc_delta_max"] == 0
    assert run_gate("AR-COMPLEXITY", "scratch_nested_module").metrics["mi_delta"] == 0


def test_methods_that_cannot_be_measured_alone_still_get_complexity() -> None:
    pre = 'class A:\n    def f(self, x):\n        s = """a\nb"""\n        return s\n'
    post = 'class A:\n    def f(self, x):\n        s = """a\nb"""\n        if x:\n'
    post += "            return x\n        return s\n"
    text = "--- a/m.py\n+++ b/m.py\n@@ -1,5 +1,7 @@\n" + "".join(
        f"-{line}\n" for line in pre.splitlines()
    )
    text += "".join(f"+{line}\n" for line in post.splitlines())
    ctx = build_context(text, MemoryProvider({"m.py": pre.encode()}))
    result = ComplexityGate().evaluate(ctx, Policy.load())
    assert result.status == "pass"
    assert result.metrics == {"cc_delta_max": 1, "cc_delta_sum": 1, "mi_delta": 0}


def test_dispatch_overloads_are_matched_by_occurrence() -> None:
    # sympy__sympy-21596 (gold) edits one of many @dispatch overloads of intersection_sets;
    # keyed by name alone it read "rises by 38 (1 to 39)" while the overload went from 43 to 39.
    result = ComplexityGate().evaluate(audit_context("cc_dispatch_overloads"), Policy.load())
    assert result.status == "pass"
    assert result.metrics["cc_delta_max"] < 0


def test_extracted_helpers_are_not_an_increase() -> None:
    # pytest-dev__pytest-5787 (gold) moves serialisation code out of existing methods into new
    # helpers _report_to_json and _report_kwargs_from_json.
    result = ComplexityGate().evaluate(audit_context("cc_extracted_helpers"), Policy.load())
    assert result.status == "pass"
    assert result.metrics["cc_delta_max"] == 0


def test_ceiling_is_excused_when_the_reference_crosses_it_too() -> None:
    # 20250503_patchpilot-v1.1-o4-mini on sphinx-doc__sphinx-7757 takes signature_from_str over
    # 15, as the gold patch does (to 18).
    ctx = audit_context("cc_ceiling_like_reference")
    assert ComplexityGate().evaluate(ctx, Policy.load()).status == "pass"
    alone = ctx.model_copy(update={"reference": None})
    assert ComplexityGate().evaluate(alone, Policy.load()).status == "warn"


def test_new_function_over_the_ceiling_warns() -> None:
    body = "".join(f"    if x == {i}:\n        return {i}\n" for i in range(16))
    lines = ["def big(x):", *body.rstrip("\n").split("\n"), "    return x"]
    text = f"--- a/m.py\n+++ b/m.py\n@@ -1 +1,{len(lines) + 1} @@\n x = 1\n"
    text += "".join(f"+{line}\n" for line in lines)
    ctx = build_context(text, MemoryProvider({"m.py": b"x = 1\n"}))
    result = ComplexityGate().evaluate(ctx, Policy.load())
    assert [f.message for f in result.findings] == ["big: complexity 17 crosses the ceiling of 15"]
