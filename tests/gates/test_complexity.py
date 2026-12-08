from tests.support import run_gate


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
