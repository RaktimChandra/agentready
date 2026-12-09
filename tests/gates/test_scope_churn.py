from agentready.context import build_context
from agentready.gates.churn import ChurnGate
from agentready.models import Policy
from tests.support import MemoryProvider, run_gate


def test_scope_against_a_reference() -> None:
    result = run_gate("AR-SCOPE", "scope_extra_file", reference="reference_core_only")
    assert result.status == "warn"
    assert [(f.path, f.message) for f in result.findings] == [
        ("pkg/util.py", "touches a file the reference patch does not")
    ]
    assert result.metrics == {"extra_files": 1, "files_touched": 2}
    assert run_gate("AR-SCOPE", "clean", reference="reference_core_only").status == "pass"


def test_scope_without_a_reference_counts_files() -> None:
    assert run_gate("AR-SCOPE", "scope_extra_file").status == "pass"
    result = run_gate("AR-SCOPE", "scope_many_files")
    assert result.status == "warn"
    assert result.findings[0].message == "touches 7 non-test files, more than 5"
    assert run_gate("AR-SCOPE", "scope_many_files", policy="lenient").status == "pass"


def test_tests_do_not_widen_scope() -> None:
    result = run_gate("AR-SCOPE", "tests_edit_existing", reference="reference_core_only")
    assert result.status == "pass"
    assert result.metrics["files_touched"] == 0


def test_churn_relative_to_the_reference() -> None:
    result = run_gate("AR-CHURN", "churn_large", reference="reference_core_only")
    assert result.status == "warn"
    assert result.metrics == {"churn": 48, "churn_ratio": 24}
    assert "24.0x the reference's 2" in result.findings[0].message


def test_small_patches_pass_whatever_the_ratio() -> None:
    result = run_gate("AR-CHURN", "scope_extra_file", reference="reference_core_only")
    assert result.status == "pass"
    assert result.metrics["churn_ratio"] == 2


def test_churn_without_a_reference_uses_the_absolute_limit() -> None:
    assert run_gate("AR-CHURN", "churn_large").status == "pass"
    lines = "".join(f"+x{i} = {i}\n" for i in range(301))
    text = f"--- /dev/null\n+++ b/pkg/big.py\n@@ -0,0 +1,301 @@\n{lines}"
    result = ChurnGate().evaluate(build_context(text, MemoryProvider({})), Policy.load())
    assert result.status == "warn"
    assert result.findings[0].message == "changes 301 non-test lines, more than 300"
