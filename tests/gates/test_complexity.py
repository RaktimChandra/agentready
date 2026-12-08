from agentready.context import build_context
from agentready.gates.complexity import ComplexityGate
from agentready.models import Policy
from tests.support import MemoryProvider, run_gate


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
    result = run_gate("AR-COMPLEXITY", "complexity_ceiling", reference="complexity_ceiling")
    assert [f.message for f in result.findings] == [
        "clamp: complexity 19 crosses the ceiling of 15"
    ]


def test_new_functions_start_from_a_baseline_of_one() -> None:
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
