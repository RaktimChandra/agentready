"""End-to-end tests of the command line against a temporary git repository."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agentready.cli import app
from tests.support import GATE_DIFFS, PROJECT, GitRepo, git, project_files

runner = CliRunner()


@pytest.fixture
def repo(make_repo: GitRepo) -> Path:
    """The fixture project committed to git, then moved on so HEAD differs from the base."""
    path = make_repo(project_files())
    (path / "pkg" / "core.py").write_text("# rewritten after the base commit\n")
    git(path, "commit", "-qam", "later")
    return path


def run(*args: str, stdin: str | None = None) -> tuple[int, str]:
    result = runner.invoke(app, list(args), input=stdin)
    return result.exit_code, result.output


def diff(name: str) -> str:
    return str(GATE_DIFFS / f"{name}.diff")


@pytest.mark.parametrize(
    ("case", "code"),
    [("clean", 0), ("tests_edit_existing", 0), ("debug_print", 2), ("apply_stale_context", 2)],
)
def test_exit_codes_against_a_git_base(repo: Path, case: str, code: int) -> None:
    exit_code, _ = run("check", diff(case), "--repo", str(repo), "--base", "HEAD~1")
    assert exit_code == code


def test_fail_on_review(repo: Path) -> None:
    args = ("check", diff("tests_modify_existing"), "--repo", str(repo), "--base", "HEAD~1")
    assert run(*args, "--fail-on", "review")[0] == 1
    assert run("check", diff("debug_print"), "--repo", str(PROJECT), "--fail-on", "review")[0] == 2


def test_working_tree_is_the_default_provider() -> None:
    code, output = run("check", diff("debug_print"), "--repo", str(PROJECT))
    assert code == 2
    assert "AgentReady: BLOCK" in output
    assert "pkg/core.py:7 adds print() call" in output


def test_formats_and_output_file(repo: Path, tmp_path: Path) -> None:
    base = ("--repo", str(repo), "--base", "HEAD~1")
    code, output = run("check", diff("debug_print"), *base, "--format", "json")
    assert code == 2 and json.loads(output)["verdict"] == "block"
    code, output = run("check", diff("debug_print"), *base, "--format", "markdown")
    assert output.startswith("**AgentReady: BLOCK**")
    target = tmp_path / "report.sarif"
    code, output = run(
        "check", diff("debug_print"), *base, "--format", "sarif", "--output", str(target)
    )
    assert code == 2 and output == ""
    assert json.loads(target.read_text())["version"] == "2.1.0"
    text_target = tmp_path / "report.txt"
    run("check", diff("clean"), *base, "--output", str(text_target))
    assert "AgentReady: READY" in text_target.read_text()


def test_patch_from_stdin_with_reference_and_policy(repo: Path) -> None:
    patch = Path(diff("style_todo")).read_text()
    args = ("check", "-", "--repo", str(repo), "--base", "HEAD~1")
    assert run(*args, "--fail-on", "review", stdin=patch)[0] == 1
    assert run(*args, "--fail-on", "review", "--policy", "lenient", stdin=patch)[0] == 0
    scope = Path(diff("scope_extra_file")).read_text()
    reference = ("--reference", diff("reference_core_only"))
    code, output = run(*args, *reference, "--fail-on", "review", stdin=scope)
    assert code == 1 and "touches a file the reference patch does not" in output


@pytest.mark.parametrize(
    "args",
    [
        ("check", "missing.diff"),
        ("check", diff("clean"), "--policy", "nonexistent"),
        ("check", diff("clean"), "--format", "xml"),
        ("check", diff("clean"), "--repo", "/nonexistent/path"),
        ("check", diff("clean"), "--repo", "/", "--base", "HEAD"),
        ("study",),
        ("no-such-command",),
    ],
)
def test_usage_and_internal_errors_exit_3(args: tuple[str, ...]) -> None:
    assert run(*args)[0] == 3


def test_gates_lists_every_gate() -> None:
    code, output = run("gates")
    assert code == 0
    assert "AR-APPLY" in output and "AR-API" in output


def test_module_entry_point() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "agentready", "check", diff("clean"), "--repo", str(PROJECT)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "AgentReady: READY" in result.stdout
