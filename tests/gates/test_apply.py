import pytest

from tests.support import run_gate


def test_clean_patch_passes() -> None:
    result = run_gate("AR-APPLY", "clean")
    assert result.status == "pass"
    assert result.metrics == {"hunks": 1, "rejected_hunks": 0}


def test_stale_line_numbers_pass() -> None:
    assert run_gate("AR-APPLY", "apply_offset").status == "pass"


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ("apply_stale_context", "hunk 1 rejected: context does not match the pre-image"),
        ("apply_missing_file", "pre-image not found"),
        ("apply_empty", "patch is empty: it changes no files"),
    ],
)
def test_unappliable_patches_fail(case: str, message: str) -> None:
    result = run_gate("AR-APPLY", case)
    assert result.status == "fail"
    assert [finding.message for finding in result.findings] == [message]
