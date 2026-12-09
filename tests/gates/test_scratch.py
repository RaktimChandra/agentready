from agentready.engine import evaluate
from agentready.models import Policy
from tests.support import audit_context, run_gate


def test_reproduction_script_fails() -> None:
    result = run_gate("AR-SCRATCH", "scratch_reproduce")
    assert result.status == "fail"
    (finding,) = result.findings
    assert finding.path == "reproduce_issue.py"
    assert "reproduce*.py" in finding.message
    assert result.metrics == {"scratch_files": 1}


def test_new_top_level_file_fails_unless_the_policy_allows_it() -> None:
    assert run_gate("AR-SCRATCH", "scratch_toplevel").status == "fail"
    assert run_gate("AR-SCRATCH", "scratch_toplevel", policy="lenient").status == "pass"


def test_new_module_inside_the_package_passes() -> None:
    assert run_gate("AR-SCRATCH", "scratch_nested_module").status == "pass"
    assert run_gate("AR-SCRATCH", "tests_new_file").status == "pass"


def test_top_level_file_the_reference_also_adds_passes() -> None:
    result = run_gate("AR-SCRATCH", "scratch_toplevel", reference="scratch_toplevel")
    assert result.status == "pass"


def test_a_scratch_file_is_judged_once() -> None:
    # 20241022_tools_claude-3-5-haiku on django__django-16569 leaves reproduce_formset_error.py
    # behind, with a print, a hard-coded SECRET_KEY and an unused import.
    report = evaluate(audit_context("scratch_counted_once"), Policy.load())
    statuses = {gate.gate: gate.status for gate in report.gates}
    assert report.verdict == "block"
    assert statuses["AR-SCRATCH"] == "fail"
    for gate in ("AR-DEBUG", "AR-LINT", "AR-SECURITY", "AR-SCOPE", "AR-CHURN", "AR-STYLE"):
        assert statuses[gate] == "pass", gate
    churn = next(gate for gate in report.gates if gate.gate == "AR-CHURN")
    assert churn.metrics["churn"] == 2
