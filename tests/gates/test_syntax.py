from agentready.context import build_context
from agentready.gates.syntax import SyntaxGate
from agentready.models import Policy
from tests.support import MemoryProvider, run_gate


def test_valid_python_passes() -> None:
    result = run_gate("AR-SYNTAX", "clean")
    assert result.status == "pass"
    assert result.metrics == {"files_checked": 1}


def test_broken_python_fails_with_location() -> None:
    result = run_gate("AR-SYNTAX", "syntax_error")
    assert result.status == "fail"
    (finding,) = result.findings
    assert (finding.path, finding.line) == ("pkg/core.py", 6)
    assert finding.message.startswith("syntax error: ")


def test_already_broken_files_are_not_blamed_on_the_patch() -> None:
    provider = MemoryProvider({"x.py": b"def broken(:\n    pass\n"})
    text = "--- a/x.py\n+++ b/x.py\n@@ -1,2 +1,2 @@\n def broken(:\n-    pass\n+    return\n"
    ctx = build_context(text, provider)
    assert SyntaxGate().evaluate(ctx, Policy.load()).status == "pass"


def test_non_python_and_deleted_files_are_ignored() -> None:
    assert run_gate("AR-SYNTAX", "tests_delete_file").metrics == {"files_checked": 0}
    assert run_gate("AR-SYNTAX", "scratch_toplevel").metrics == {"files_checked": 1}
