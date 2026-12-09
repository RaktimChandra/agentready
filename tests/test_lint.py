import subprocess
from typing import Any

import pytest

from agentready.context import build_context
from agentready.lint import LintFinding, correctness, matches, new_findings, style
from agentready.models import Policy
from tests.support import MemoryProvider, audit_context, context


@pytest.mark.parametrize(
    ("rule", "selectors", "expected"),
    [
        ("E711", ["E"], True),
        ("E902", ["E9"], True),
        ("E711", ["E9"], False),
        ("ERA001", ["E"], False),
        ("PLE0101", ["PLE"], True),
        ("PLR0913", ["PLE"], False),
        ("S602", ["S602", "S603"], True),
        ("S6021", ["S602"], True),
        ("invalid-syntax", ["E"], False),
    ],
)
def test_rule_selection(rule: str, selectors: list[str], expected: bool) -> None:
    assert matches(rule, selectors) is expected


def test_only_introduced_findings_are_new() -> None:
    (finding,) = new_findings(context("lint_undefined_name"), Policy.load())
    assert (finding.path, finding.line, finding.rule) == ("pkg/core.py", 7, "F821")


def test_moved_code_keeps_its_existing_findings() -> None:
    # pkg/util.py already has an unused `import re`; reordering functions must not blame the patch.
    assert new_findings(context("lint_moved_code"), Policy.load()) == []


def test_added_files_have_no_baseline() -> None:
    found = new_findings(context("scratch_nested_module"), Policy.load())
    assert found == []
    assert new_findings(context("tests_new_file"), Policy.load()) == []


def test_ruff_runs_once_per_context_and_not_at_all_without_python(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[Any] = []
    real_run = subprocess.run

    def counting_run(*args: Any, **kwargs: Any) -> Any:
        calls.append(args)
        return real_run(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", counting_run)
    ctx = context("security_shell")
    policy = Policy.load()
    first = new_findings(ctx, policy)
    assert new_findings(ctx, policy) == first
    assert len(calls) == 1
    new_findings(context("scratch_toplevel"), policy)
    assert len(calls) == 2
    new_findings(context("tests_delete_file"), policy)
    assert len(calls) == 2


def test_more_specific_selectors_decide_the_family() -> None:
    policy = Policy.load()
    found = [
        LintFinding("a.py", 1, "F401", "unused"),
        LintFinding("a.py", 2, "F821", "undefined"),
        LintFinding("a.py", 3, "E902", "io error"),
        LintFinding("a.py", 4, "E711", "none comparison"),
        LintFinding("a.py", 5, "S602", "shell"),
    ]
    assert [f.rule for f in correctness(found, policy)] == ["F821", "E902"]
    assert [f.rule for f in style(found, policy)] == ["F401", "E711"]


@pytest.mark.parametrize(
    ("case", "rule"),
    [
        # django__django-15851: the existing Popen(..., shell=True) in version.py was re-indented.
        ("s602_reindented", "S602"),
        # django__django-13089 (gold): an existing DELETE FROM %s query was re-wrapped.
        ("s608_rewrapped", "S608"),
        # django__django-11276 (gold): the import block's first line changed.
        ("i001_first_line", "I001"),
    ],
)
def test_editing_an_already_offending_line_is_not_new(case: str, rule: str) -> None:
    found = new_findings(audit_context(case), Policy.load())
    assert rule not in {f.rule for f in found}


def test_a_count_increase_is_attributed_to_added_lines() -> None:
    pre = "import os\nos.system('a')\n"
    post = "import os\nos.system('a')\nx = 1\nos.system('b')\n"
    text = "--- a/m.py\n+++ b/m.py\n@@ -1,2 +1,4 @@\n import os\n os.system('a')\n+x = 1\n"
    text += "+os.system('b')\n"
    ctx = build_context(text, MemoryProvider({"m.py": pre.encode()}))
    assert ctx.files[0].post == post
    (finding,) = [f for f in new_findings(ctx, Policy.load()) if f.rule == "S605"]
    assert finding.line == 4
