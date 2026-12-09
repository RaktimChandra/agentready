import pytest

from agentready.context import build_context
from agentready.gates.debug import DebugGate
from agentready.models import GateResult, Policy
from tests.support import MemoryProvider, run_gate


@pytest.mark.parametrize(
    ("case", "messages"),
    [
        ("debug_print", ["adds print() call"]),
        ("debug_breakpoint", ["adds debugger hook breakpoint()"]),
        ("debug_pdb", ["adds debugger import", "adds debugger hook set_trace()"]),
    ],
)
def test_debug_leftovers_fail(case: str, messages: list[str]) -> None:
    result = run_gate("AR-DEBUG", case)
    assert result.status == "fail"
    assert [f.message for f in result.findings] == messages
    assert result.metrics == {"debug_statements": len(messages)}


@pytest.mark.parametrize(
    "case", ["clean", "debug_print_allowed", "debug_docstring_print", "tests_edit_existing"]
)
def test_legitimate_changes_pass(case: str) -> None:
    assert run_gate("AR-DEBUG", case).status == "pass"


def added_to(path: str, line: str, pre: str = "x = 1\n") -> GateResult:
    text = f"--- a/{path}\n+++ b/{path}\n@@ -1 +1,2 @@\n x = 1\n+{line}\n"
    ctx = build_context(text, MemoryProvider({path: pre.encode()}))
    return DebugGate().evaluate(ctx, Policy.load())


def test_console_log_in_javascript() -> None:
    assert added_to("web/app.js", "console.log(x);").status == "fail"
    assert added_to("docs/notes.md", "console.log(x);").status == "pass"


def test_unparsable_python_falls_back_to_text() -> None:
    assert added_to("pkg/a.py", "print(x  # broken").status == "fail"
    assert added_to("pkg/a.py", "import ipdb; ipdb.set_trace(").status == "fail"
    assert added_to("pkg/a.py", "result = (  # print(x)").status == "pass"
    assert added_to("pkg/a.py", "print(x  # broken", pre="print(1)\nx = 1\n").status == "pass"


def test_method_named_print_is_not_a_print() -> None:
    assert added_to("pkg/a.py", "doc.print(x)").status == "pass"
