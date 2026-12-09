import pytest

from agentready.context import build_context, is_test_path
from agentready.providers import DirectoryProvider, GitTreeProvider
from tests.support import (
    PROJECT,
    GitRepo,
    MemoryProvider,
    audit_context,
    context,
    gate_diff,
    project_files,
)


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("tests/test_core.py", True),
        ("pkg/tests/helpers.py", True),
        ("testing/plugin.py", True),
        ("pkg/test_core.py", True),
        ("pkg/core_test.py", True),
        ("pkg/conftest.py", True),
        ("test_repro.py", True),
        ("pkg/core.py", False),
        ("pkg/testing.py", False),
        ("pkg/contest.py", False),
        ("docs/tests.rst", False),
        ("pkg/test_data.json", False),
    ],
)
def test_is_test_path(path: str, expected: bool) -> None:
    assert is_test_path(path) is expected


def test_modified_file_has_both_images() -> None:
    (change,) = context("clean").files
    assert change.status == "modified" and change.is_python and not change.is_test
    assert change.pre == (PROJECT / "pkg/core.py").read_text()
    assert change.post is not None and '"""Return the sum of a and b."""' in change.post
    assert change.added_lines == [(7, '    """Return the sum of a and b."""')]
    assert (change.added, change.removed, change.hunks, change.rejected_hunks) == (1, 0, 1, 0)
    assert change.apply_issues == []


def test_stale_line_numbers_still_apply() -> None:
    (change,) = context("apply_offset").files
    assert change.apply_issues == []
    assert change.post is not None and "return b + a" in change.post


def test_stale_context_is_rejected() -> None:
    (change,) = context("apply_stale_context").files
    assert change.rejected_hunks == 1
    assert change.apply_issues[0].line == 6
    assert change.post == change.pre


def test_missing_pre_image_rejects_every_hunk() -> None:
    (change,) = context("apply_missing_file").files
    assert change.pre is None and change.post is None
    assert change.rejected_hunks == 1
    assert [issue.message for issue in change.apply_issues] == ["pre-image not found"]
    assert change.added_lines == [(2, "x = 2")]


def test_added_and_deleted_files() -> None:
    by_path = {f.path: f for f in context("scratch_reproduce").files}
    added = by_path["reproduce_issue.py"]
    assert added.status == "added" and added.pre is None and added.post
    (deleted,) = context("tests_delete_file").files
    assert deleted.status == "deleted" and deleted.post is None and deleted.pre
    assert deleted.is_test and deleted.apply_issues == []


def test_adding_an_existing_file_is_an_apply_issue() -> None:
    text = "--- /dev/null\n+++ b/pkg/core.py\n@@ -0,0 +1 @@\n+x = 1\n"
    (change,) = build_context(text, DirectoryProvider(PROJECT)).files
    assert [issue.message for issue in change.apply_issues] == [
        "file already exists in the pre-image"
    ]


def test_binary_changes() -> None:
    stub = "diff --git a/logo.png b/logo.png\nindex 1111111..2222222 100644\n"
    stub += "Binary files a/logo.png and b/logo.png differ\n"
    (change,) = build_context(stub, DirectoryProvider(PROJECT)).files
    assert change.is_binary and change.apply_issues
    payload = "diff --git a/a.bin b/a.bin\nnew file mode 100644\nindex 0000000..1234567\n"
    payload += "GIT binary patch\nliteral 1\nIcmZ?d00001\n\nliteral 0\nHcmV?d00001\n\n"
    (change,) = build_context(payload, DirectoryProvider(PROJECT)).files
    assert change.is_binary and change.apply_issues == []


def test_binary_pre_image() -> None:
    text = "--- a/blob.py\n+++ b/blob.py\n@@ -1 +1 @@\n-a\n+b\n"
    (change,) = build_context(text, MemoryProvider({"blob.py": b"\x00\x01"})).files
    assert change.is_binary
    assert [issue.message for issue in change.apply_issues] == ["pre-image is binary"]


def test_malformed_file_is_an_apply_issue() -> None:
    text = "--- a/pkg/core.py\n+++ b/pkg/core.py\n@@ -1,5 +1,5 @@\n-x\n+y\n"
    (change,) = build_context(text, DirectoryProvider(PROJECT)).files
    assert change.apply_issues[0].message.startswith("malformed")


def test_reference_and_meta() -> None:
    ctx = context("scope_extra_file", reference="reference_core_only")
    assert ctx.meta == {"case": "scope_extra_file"}
    assert ctx.reference is not None
    assert [f.path for f in ctx.reference.files] == ["pkg/core.py"]


def test_git_tree_provider_gives_the_same_context(make_repo: GitRepo) -> None:
    repo = make_repo(project_files())
    with GitTreeProvider(repo, "HEAD") as provider:
        from_git = build_context(gate_diff("tests_weaken"), provider)
    assert from_git.files == context("tests_weaken").files


def test_repeated_diffs_of_one_file_apply_in_sequence() -> None:
    first = "--- a/m.py\n+++ b/m.py\n@@ -1,3 +1,3 @@\n a = 1\n-b = 2\n+b = 20\n c = 3\n"
    second = "--- a/m.py\n+++ b/m.py\n@@ -2,2 +2,3 @@\n b = 20\n c = 3\n+d = 4\n"
    provider = MemoryProvider({"m.py": b"a = 1\nb = 2\nc = 3\n"})
    (change,) = build_context(first + second, provider).files
    assert change.post == "a = 1\nb = 20\nc = 3\nd = 4\n"
    assert change.added_lines == [(2, "b = 20"), (4, "d = 4")]
    assert change.removed_lines == [(2, "b = 2")]
    assert (change.added, change.removed, change.hunks, change.rejected_hunks) == (2, 1, 2, 0)
    stale = "--- a/m.py\n+++ b/m.py\n@@ -2 +2 @@\n-b = 2\n+b = 200\n"
    (change,) = build_context(first + stale, provider).files
    assert change.rejected_hunks == 1 and change.apply_issues


def test_filling_an_existing_empty_file_reads_its_pre_image() -> None:
    # 20240728_sweagent_gpt4o on django__django-14053 writes into the existing, empty
    # tests/i18n/sampleproject/sampleproject/settings.py with an `@@ -0,0 +1,12 @@` hunk and no
    # new-file header; it used to be treated as creating the file and rejected.
    (change,) = audit_context("apply_existing_empty_file").files
    assert change.status == "modified"
    assert change.pre == ""
    assert change.apply_issues == []
    assert change.post is not None and change.post.startswith("import os\n")
