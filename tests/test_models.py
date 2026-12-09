from importlib import resources
from pathlib import Path

import pytest
from pydantic import ValidationError

from agentready.models import FileChange, Finding, PatchContext, Policy, Report


def test_bundled_policies_load_and_differ() -> None:
    names = Policy.bundled()
    assert names == ["default", "lenient", "strict"]
    policies = {name: Policy.load(name) for name in names}
    assert policies["strict"].cc_abs < policies["default"].cc_abs < policies["lenient"].cc_abs
    assert all(p.name == name for name, p in policies.items())


def test_policy_loads_from_file(tmp_path: Path) -> None:
    default = (resources.files("agentready") / "policies" / "default.toml").read_text()
    custom = tmp_path / "mine.toml"
    custom.write_text(default.replace('name = "default"', 'name = "mine"'))
    assert Policy.load(custom).name == "mine"
    assert Policy.load(str(custom)).name == "mine"


def test_unknown_policy_name_lists_alternatives() -> None:
    with pytest.raises(ValueError, match="default, lenient, strict"):
        Policy.load("nonexistent")


def test_policy_rejects_unknown_keys(tmp_path: Path) -> None:
    custom = tmp_path / "bad.toml"
    custom.write_text('name = "bad"\nmystery = 1\n')
    with pytest.raises(ValidationError):
        Policy.load(custom)


def test_penalty_is_zero_for_pass_and_skip() -> None:
    policy = Policy.load()
    assert policy.penalty("AR-TESTS", "pass") == 0
    assert policy.penalty("AR-TESTS", "skip") == 0
    assert policy.penalty("AR-TESTS", "warn") == 10
    assert policy.penalty("AR-TESTS", "fail") == 40


def test_models_are_frozen() -> None:
    finding = Finding(gate="AR-LINT", severity="block", message="x")
    with pytest.raises(ValidationError):
        finding.message = "y"  # type: ignore[misc]


def test_report_score_is_bounded() -> None:
    with pytest.raises(ValidationError):
        Report(verdict="ready", score=101, gates=[])


def test_memo_computes_once() -> None:
    ctx = PatchContext(files=[])
    calls: list[int] = []

    def compute() -> int:
        calls.append(1)
        return 42

    assert ctx.memo("answer", compute) == 42
    assert ctx.memo("answer", compute) == 42
    assert calls == [1]


def test_file_change_pre_path_follows_renames() -> None:
    renamed = FileChange(
        path="new.py", old_path="old.py", status="renamed", is_python=True, is_test=False
    )
    assert renamed.pre_path == "old.py"
    modified = FileChange(path="a.py", status="modified", is_python=True, is_test=False)
    assert modified.pre_path == "a.py"
