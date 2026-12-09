from pathlib import Path

import pytest

from agentready.context import build_context
from agentready.engine import evaluate
from agentready.gates.scratch import ScratchGate
from agentready.models import Policy
from agentready.providers import DirectoryProvider, PreImageProvider
from tests.support import MemoryProvider, audit_context, run_gate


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


@pytest.mark.parametrize(
    ("case", "directory"),
    [
        # 20250110_learn_by_interact_claude3.5 on django__django-13837 and pylint-dev__pylint-8898:
        # both ended as `review` because their scratch trees were not recognised.
        ("scratch_new_dir_test_pkg", "test_pkg/"),
        ("scratch_new_dir_reproduce", "reproduce/"),
    ],
)
def test_files_in_a_new_top_level_directory_are_scratch(case: str, directory: str) -> None:
    result = ScratchGate().evaluate(audit_context(case), Policy.load())
    assert result.status == "fail"
    assert all(directory in f.message for f in result.findings)
    lenient = ScratchGate().evaluate(audit_context(case), Policy.load("lenient"))
    assert lenient.status == "pass"


def added(*paths: str) -> str:
    header = "diff --git a/{0} b/{0}\nnew file mode 100644\n--- /dev/null\n+++ b/{0}\n"
    return "".join(header.format(path) + "@@ -0,0 +1 @@\n+x\n" for path in paths)


def scratch(text: str, provider: PreImageProvider, reference: str | None = None) -> list[str]:
    ctx = build_context(text, provider, reference)
    return [f.path or "" for f in ScratchGate().evaluate(ctx, Policy.load("lenient")).findings]


def test_scratch_directories_and_compiled_files(tmp_path: Path) -> None:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "build").mkdir()
    provider = DirectoryProvider(tmp_path)
    text = added(
        "dist/pkg-1.0.tar.gz",
        "pkg.egg-info/PKG-INFO",
        "pkg/__pycache__/core.cpython-311.pyc",
        "pkg/stale.pyc",
        "build/notes.txt",
        "pkg/new_module.py",
    )
    assert scratch(text, provider) == [
        "dist/pkg-1.0.tar.gz",
        "pkg.egg-info/PKG-INFO",
        "pkg/__pycache__/core.cpython-311.pyc",
        "pkg/stale.pyc",
    ]


def test_directory_names_alone_decide_when_the_provider_cannot_tell() -> None:
    text = added("build/lib/requests/api.py", "examples/demo.py")
    assert scratch(text, MemoryProvider({})) == ["build/lib/requests/api.py"]


def test_new_directories_the_reference_adds_are_not_scratch(tmp_path: Path) -> None:
    text = added("tmp/fixture.py")
    assert scratch(text, DirectoryProvider(tmp_path), reference=text) == []
