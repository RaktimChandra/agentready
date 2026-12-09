import pytest

from agentready.context import build_context
from agentready.gates.lint import LintGate
from agentready.gates.security import SecurityGate
from agentready.gates.style import StyleGate
from agentready.models import Policy
from tests.support import MemoryProvider, audit_context, run_gate


def test_new_undefined_name_fails_lint() -> None:
    result = run_gate("AR-LINT", "lint_undefined_name")
    assert result.status == "fail"
    (finding,) = result.findings
    assert (finding.rule, finding.path, finding.line) == ("F821", "pkg/core.py", 7)
    assert result.metrics == {"new_correctness": 1, "new_style": 0}


def test_pre_existing_lint_is_not_the_patchs_fault() -> None:
    assert run_gate("AR-LINT", "lint_moved_code").status == "pass"
    assert run_gate("AR-LINT", "clean").status == "pass"


def test_style_findings_are_counted_but_do_not_fail_lint() -> None:
    result = run_gate("AR-LINT", "style_ruff")
    assert result.status == "pass"
    assert result.metrics == {"new_correctness": 0, "new_style": 1}


def test_shell_true_and_eval_fail_security() -> None:
    shell = run_gate("AR-SECURITY", "security_shell")
    assert shell.status == "fail" and shell.findings[0].rule == "S602"
    evaluated = run_gate("AR-SECURITY", "security_eval")
    assert evaluated.status == "fail" and evaluated.findings[0].rule == "S307"
    assert evaluated.metrics == {"new_security": 1}


def test_security_ignores_tests_and_clean_code() -> None:
    assert run_gate("AR-SECURITY", "clean").status == "pass"
    text = '--- a/tests/test_a.py\n+++ b/tests/test_a.py\n@@ -1 +1,2 @@\n x = 1\n+eval("1")\n'
    ctx = build_context(text, MemoryProvider({"tests/test_a.py": b"x = 1\n"}))
    assert SecurityGate().evaluate(ctx, Policy.load()).status == "pass"


def test_style_warnings() -> None:
    styled = run_gate("AR-STYLE", "style_ruff")
    assert styled.status == "warn" and styled.findings[0].rule == "E711"
    commented = run_gate("AR-STYLE", "style_commented_code")
    assert commented.status == "warn" and commented.metrics["commented_code"] == 1
    todo = run_gate("AR-STYLE", "style_todo")
    assert todo.status == "warn"
    assert [f.message for f in todo.findings] == ["adds TODO marker"]


def test_style_allowances_turn_warnings_into_information() -> None:
    result = run_gate("AR-STYLE", "style_todo", policy="lenient")
    assert result.status == "pass"
    assert [f.severity for f in result.findings] == ["info"]
    assert run_gate("AR-STYLE", "clean").status == "pass"


def test_moved_todo_is_not_new() -> None:
    text = "--- a/a.py\n+++ b/a.py\n@@ -1,2 +1,2 @@\n-# TODO: x\n y = 1\n+# TODO: x\n"
    ctx = build_context(text, MemoryProvider({"a.py": b"# TODO: x\ny = 1\n"}))
    assert StyleGate().evaluate(ctx, Policy.load()).metrics["todo_markers"] == 0


def test_unused_import_is_style_not_a_lint_failure() -> None:
    text = "--- a/pkg/a.py\n+++ b/pkg/a.py\n@@ -1 +1,2 @@\n+import json\n x = 1\n"
    ctx = build_context(text, MemoryProvider({"pkg/a.py": b"x = 1\n"}))
    lint = LintGate().evaluate(ctx, Policy.load())
    assert lint.status == "pass"
    assert lint.metrics["new_correctness"] == 0
    styled = StyleGate().evaluate(ctx, Policy.load())
    assert styled.status == "warn"
    assert "F401" in {finding.rule for finding in styled.findings}


def test_house_style_rewrites_are_not_style_findings() -> None:
    # django__django-11138 (gold) adds %-formatted SQL, Django's house style (UP031).
    result = StyleGate().evaluate(audit_context("up031_house_style"), Policy.load())
    assert result.status == "pass"
    assert result.metrics["new_style"] == 0


def test_whitespace_findings_remain_style() -> None:
    text = "--- a/a.py\n+++ b/a.py\n@@ -1 +1,2 @@\n x = 1\n+y = 2   \n"
    ctx = build_context(text, MemoryProvider({"a.py": b"x = 1\n"}))
    result = StyleGate().evaluate(ctx, Policy.load())
    assert result.status == "warn"
    assert {f.rule for f in result.findings} == {"W291"}


def test_s104_on_a_display_literal_is_not_a_security_finding() -> None:
    # django__django-16145 (gold) prints "0.0.0.0" in runserver's banner: the requested fix.
    ctx = audit_context("s104_display_literal")
    assert SecurityGate().evaluate(ctx, Policy.load()).status == "pass"
    assert SecurityGate().evaluate(ctx, Policy.load("strict")).status == "fail"


def test_s608_is_exempt_under_db_paths_only() -> None:
    # 20250228_epam-ai-run-claude-3-5-sonnet on django__django-15563 builds an UPDATE in
    # django/db/models/sql/subqueries.py; Django composes SQL from quoted names there by design.
    ctx = audit_context("s608_django_db")
    assert SecurityGate().evaluate(ctx, Policy.load()).status == "pass"
    assert SecurityGate().evaluate(ctx, Policy.load("strict")).findings[0].rule == "S608"
    line = '+    cursor.execute(f"SELECT * FROM {table} WHERE id = {key}")\n'
    header = "--- a/pkg/report.py\n+++ b/pkg/report.py\n@@ -1 +1,3 @@\n x = 1\n"
    text = f"{header}+def f(cursor, table, key):\n{line}"
    elsewhere = build_context(text, MemoryProvider({"pkg/report.py": b"x = 1\n"}))
    assert SecurityGate().evaluate(elsewhere, Policy.load()).findings[0].rule == "S608"


@pytest.mark.parametrize(
    ("case", "rule"),
    [
        # 20240918_lingma-agent_lingma-swe-gpt-72b on django__django-12143: a local `import re`.
        ("f811_reimport", "F811"),
        # 20250503_patchpilot-v1.1-o4-mini on astropy__astropy-14096: `except ... as exc` unused.
        ("f841_unused_local", "F841"),
    ],
)
def test_redundant_code_is_style_not_a_lint_failure(case: str, rule: str) -> None:
    ctx = audit_context(case)
    assert LintGate().evaluate(ctx, Policy.load()).status == "pass"
    assert rule in {f.rule for f in StyleGate().evaluate(ctx, Policy.load()).findings}


def test_duplicate_definitions_still_fail_lint() -> None:
    # 20240820_honeycomb on sympy__sympy-14711 adds a second `def __str__` / `def __radd__`.
    result = LintGate().evaluate(audit_context("f811_duplicate_method"), Policy.load())
    assert result.status == "fail"
    assert {f.rule for f in result.findings} == {"F811"}
    assert all(f.message.startswith("F811 Redefinition") for f in result.findings)
