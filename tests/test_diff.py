import difflib
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from agentready.diff import FilePatch, apply_file, parse_patch

FIXTURES = Path(__file__).parent / "fixtures" / "parser"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text()


def first(text: str) -> FilePatch:
    return parse_patch(text)[0]


def only(text: str) -> FilePatch:
    files = parse_patch(text)
    assert len(files) == 1
    return files[0]


class TestParse:
    def test_git_file_kinds(self) -> None:
        files = {f.path: f for f in parse_patch(fixture("git_kinds.diff"))}
        assert {path: f.status for path, f in files.items()} == {
            "pkg/core.py": "modified",
            "pkg/new.py": "added",
            "pkg/gone.py": "deleted",
            "pkg/new_name.py": "renamed",
            "docs/logo.png": "modified",
            "run.sh": "modified",
        }
        assert files["pkg/core.py"].old_blob == "3b18e51a2f"
        assert files["pkg/new.py"].old_blob is None
        assert files["pkg/new.py"].old_path is None
        assert files["pkg/gone.py"].new_path is None
        assert files["pkg/gone.py"].removed == 2
        assert files["pkg/new_name.py"].old_path == "pkg/old_name.py"
        assert files["docs/logo.png"].is_binary
        assert not files["docs/logo.png"].binary_payload
        assert files["run.sh"].hunks == ()

    def test_status_comes_from_headers_not_hunk_ranges(self) -> None:
        filled = "diff --git a/e.py b/e.py\nindex e69de29..1111111 100644\n--- a/e.py\n+++ b/e.py\n"
        filled += "@@ -0,0 +1 @@\n+x = 1\n"
        assert only(filled).status == "modified"
        emptied = "--- a/e.py\n+++ b/e.py\n@@ -1 +0,0 @@\n-x = 1\n"
        assert only(emptied).status == "modified"
        created = "diff --git a/n.py b/n.py\nnew file mode 100644\n--- /dev/null\n+++ b/n.py\n"
        assert only(created + "@@ -0,0 +1 @@\n+x\n").status == "added"
        gone = "diff --git a/g.py b/g.py\ndeleted file mode 100644\n--- a/g.py\n+++ /dev/null\n"
        assert only(gone + "@@ -1 +0,0 @@\n-x\n").status == "deleted"

    def test_binary_payload_is_recognised(self) -> None:
        text = (
            "diff --git a/a.bin b/a.bin\nnew file mode 100644\nindex 0000000..1234567\n"
            "GIT binary patch\nliteral 5\nMcmZQzWMXCj00094\n\nliteral 0\nHcmV?d00001\n\n"
        )
        patch = only(text)
        assert patch.is_binary and patch.binary_payload and patch.status == "added"

    def test_chat_preamble_and_fences_are_ignored(self) -> None:
        patch = only(fixture("chat_wrapped.diff"))
        assert patch.path == "pkg/core.py"
        assert (patch.added, patch.removed) == (1, 1)

    def test_malformed_file_does_not_hide_the_others(self) -> None:
        broken, fine = parse_patch(fixture("malformed_first.diff"))
        assert broken.path == "pkg/core.py"
        assert broken.error is not None and "malformed" in broken.error
        assert fine.path == "pkg/util.py" and fine.error is None

    def test_blank_lines_between_file_diffs_are_not_content(self) -> None:
        one = "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-x\n+y\n\n"
        two = "diff --git a/b.py b/b.py\n--- a/b.py\n+++ b/b.py\n@@ -1 +1 @@\n-p\n+q\n"
        first, _ = parse_patch(one + two)
        assert first.hunks[0].lines == (("-", "x"), ("+", "y"))

    def test_stripped_trailing_context_is_restored_at_the_end_only(self) -> None:
        short = "--- a/f.py\n+++ b/f.py\n@@ -1,4 +1,4 @@\n a\n-b\n+c\n"
        restored = only(short).hunks[0]
        assert restored.lines[-2:] == ((" ", ""), (" ", ""))
        assert apply_file("a\nb\n\n\nz\n", only(short)).text == "a\nc\n\n\nz\n"
        followed = short + "--- a/g.py\n+++ b/g.py\n@@ -1 +1 @@\n-x\n+y\n"
        assert [f.error is not None for f in parse_patch(followed)] == [True, False]
        far_too_short = "--- a/f.py\n+++ b/f.py\n@@ -1,9 +1,9 @@\n a\n-b\n+c\n"
        assert only(far_too_short).error is not None

    def test_plain_diff_with_header_lookalikes_inside_a_hunk(self) -> None:
        one, two = parse_patch(fixture("plain_multi.diff"))
        assert (one.path, two.path) == ("one.py", "two.py")
        assert [kind for kind, _ in two.hunks[0].lines] == [" ", "-", "+"]

    def test_crlf_patch_parses_like_lf(self) -> None:
        lf = fixture("git_kinds.diff")
        assert parse_patch(lf.replace("\n", "\r\n")) == parse_patch(lf)

    def test_missing_final_newline_in_patch_text(self) -> None:
        patch = only("--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-a\n+b")
        assert patch.hunks[0].lines == (("-", "a"), ("+", "b"))

    def test_form_feed_is_not_a_line_break(self) -> None:
        patch = only("--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-a\x0cb\n+c\n")
        assert patch.hunks[0].lines[0] == ("-", "a\x0cb")

    def test_no_newline_markers(self) -> None:
        adds = only(fixture("adds_final_newline.diff")).hunks[0]
        assert adds.source_missing_newline and not adds.target_missing_newline
        drops = only(fixture("drops_final_newline.diff")).hunks[0]
        assert drops.target_missing_newline and not drops.source_missing_newline

    def test_empty_and_garbage_patches(self) -> None:
        assert parse_patch("") == []
        assert parse_patch("\n\n  \n") == []
        assert parse_patch("I could not find a fix for this issue.") == []


class TestApply:
    def test_exact(self) -> None:
        patch = first(fixture("git_kinds.diff"))
        result = apply_file("import os\nx = 1\ny = 3\n", patch)
        assert result.text == "import os\nx = 2\ny = 3\n"
        assert result.added_lines == [(2, "x = 2")]
        assert result.removed_lines == [(2, "x = 1")]
        assert result.rejections == []

    def test_offset_when_line_numbers_are_stale(self) -> None:
        patch = first(fixture("git_kinds.diff"))
        pre = "# header\n" * 40 + "import os\nx = 1\ny = 3\n"
        result = apply_file(pre, patch)
        assert result.rejections == []
        assert result.added_lines == [(42, "x = 2")]

    def test_nearest_match_wins(self) -> None:
        patch = only("--- a/f\n+++ b/f\n@@ -5,1 +5,1 @@\n-x\n+y\n")
        result = apply_file("x\n" * 3 + "z\n" + "x\n" * 3, patch)
        assert result.removed_lines == [(5, "x")]

    def test_fuzz_ignores_mismatched_edge_context(self) -> None:
        patch = only("--- a/f\n+++ b/f\n@@ -1,3 +1,3 @@\n stale\n-x = 1\n+x = 2\n tail\n")
        assert apply_file("fresh\nx = 1\ntail\n", patch).text == "fresh\nx = 2\ntail\n"
        assert apply_file("fresh\nx = 1\ntail\n", patch, max_fuzz=0).rejections

    def test_rejected_hunk_reports_claimed_lines(self) -> None:
        patch = only("--- a/f\n+++ b/f\n@@ -2,1 +2,1 @@\n-missing\n+added\n")
        result = apply_file("a\nb\n", patch)
        assert result.text == "a\nb\n"
        assert [r.hunk for r in result.rejections] == [1]
        assert result.added_lines == [(2, "added")]

    def test_hunks_apply_in_order(self) -> None:
        text = "--- a/f\n+++ b/f\n@@ -3 +3 @@\n-b\n+B\n@@ -1 +1 @@\n-a\n+A\n"
        result = apply_file("a\nx\nb\n", only(text))
        assert result.text == "a\nx\nB\n"
        assert [r.hunk for r in result.rejections] == [2]

    def test_crlf_pre_image_keeps_its_line_endings(self) -> None:
        patch = first(fixture("git_kinds.diff"))
        result = apply_file("import os\r\nx = 1\r\ny = 3\r\n", patch)
        assert result.text == "import os\r\nx = 2\r\ny = 3\r\n"

    def test_final_newline_markers(self) -> None:
        added = apply_file("first\nlast", only(fixture("adds_final_newline.diff")))
        assert added.text == "first\nlast\n"
        dropped = apply_file("first\nlast\n", only(fixture("drops_final_newline.diff")))
        assert dropped.text == "first\nchanged"

    def test_insertion_without_context(self) -> None:
        patch = only("--- a/f\n+++ b/f\n@@ -2,0 +3,1 @@\n+new\n")
        assert apply_file("a\nb\nc\n", patch).text == "a\nb\nnew\nc\n"

    def test_new_and_deleted_files(self) -> None:
        files = {f.path: f for f in parse_patch(fixture("git_kinds.diff"))}
        assert apply_file("", files["pkg/new.py"]).text == "def hello():\n    return 1\n"
        assert apply_file("a = 1\nb = 2\n", files["pkg/gone.py"]).text == ""


def unified(pre: list[str], post: list[str], context: int) -> str:
    body = "".join(
        difflib.unified_diff(
            [line + "\n" for line in pre],
            [line + "\n" for line in post],
            "a/mod.py",
            "b/mod.py",
            n=context,
        )
    )
    return f"diff --git a/mod.py b/mod.py\n{body}" if body else ""


LINES = st.sampled_from(["", "x = 1", "x = 2", "def f():", "    return x", "# note", "pass"])


@st.composite
def edited(draw: st.DrawFn) -> tuple[list[str], list[str]]:
    pre = draw(st.lists(LINES, max_size=40))
    post = list(pre)
    for _ in range(draw(st.integers(0, 6))):
        op = draw(st.sampled_from(["insert", "delete", "replace"]))
        index = draw(st.integers(0, len(post)))
        if op == "insert":
            post.insert(index, draw(LINES))
        elif post and index < len(post):
            if op == "delete":
                del post[index]
            else:
                post[index] = draw(LINES)
    return pre, post


@settings(max_examples=300, deadline=None)
@given(edited(), st.integers(0, 3))
def test_apply_round_trips_generated_diffs(case: tuple[list[str], list[str]], context: int) -> None:
    pre, post = case
    text = unified(pre, post, context)
    files = parse_patch(text)
    if pre == post:
        assert files == []
        return
    (patch,) = files
    result = apply_file("".join(line + "\n" for line in pre), patch, max_fuzz=0)
    assert result.rejections == []
    assert result.text == "".join(line + "\n" for line in post)
    assert len(result.added_lines) == patch.added
    assert len(result.removed_lines) == patch.removed
