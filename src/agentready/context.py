"""Build a `PatchContext`: parse the patch, fetch pre-images and apply each file diff."""

from __future__ import annotations

import difflib
from collections.abc import Mapping
from pathlib import PurePosixPath

from agentready.diff import FilePatch, apply_file, claimed_lines, parse_patch
from agentready.models import ApplyIssue, FileChange, PatchContext
from agentready.providers import PreImageProvider

_TEST_DIRS = frozenset({"tests", "testing"})


def is_test_path(path: str) -> bool:
    """The architecture's test-file rule: `tests/` or `testing/` dirs, `test_*.py`, `*_test.py`,
    `conftest.py`."""
    parts = PurePosixPath(path).parts
    if not parts:
        return False
    name = parts[-1]
    return (
        not _TEST_DIRS.isdisjoint(parts[:-1])
        or name == "conftest.py"
        or (name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py")))
    )


def build_context(
    patch_text: str,
    provider: PreImageProvider,
    reference_text: str | None = None,
    *,
    reference_provider: PreImageProvider | None = None,
    meta: Mapping[str, str] | None = None,
    max_fuzz: int = 3,
) -> PatchContext:
    """Materialise pre- and post-images for every file of the patch (and of the reference).

    The reference may be relative to a different commit than the patch (in the study the gold
    patch applies to the upstream merge base, the agent patch to the benchmark's base commit), so
    it can have its own `reference_provider`; by default it shares `provider`.
    """
    reference = None
    if reference_text is not None:
        source = reference_provider or provider
        reference = PatchContext(files=build_files(reference_text, source, max_fuzz))
    files = build_files(patch_text, provider, max_fuzz)
    return PatchContext(files=files, reference=reference, meta=dict(meta or {}))


def build_files(patch_text: str, provider: PreImageProvider, max_fuzz: int = 3) -> list[FileChange]:
    """One `FileChange` per file in the patch, with both images materialised.

    A patch may hold several diffs of the same file (some agents emit one per edit). Like
    `git apply`, each later diff applies to the result of the earlier ones, and the file is
    reported once.
    """
    changes: list[FileChange] = []
    seen: dict[str, int] = {}
    for patch in parse_patch(patch_text):
        index = seen.get(patch.path)
        if index is not None and _continues(changes[index], patch):
            changes[index] = _apply_again(changes[index], patch, max_fuzz)
            continue
        seen[patch.path] = len(changes)
        changes.append(_materialise(patch, provider, max_fuzz))
    return _mark_new_directories(changes, provider)


def _mark_new_directories(
    changes: list[FileChange], provider: PreImageProvider
) -> list[FileChange]:
    """Record, for added files below the root, whether their top-level directory is new.

    Agents create whole scratch trees (`test_project/`, `reproduce/`); AR-SCRATCH needs to know
    which top-level directories the pre-image already had. One provider query per directory.
    """
    known: dict[str, bool | None] = {}
    marked = []
    for change in changes:
        top, _, rest = change.path.partition("/")
        if change.status != "added" or not rest:
            marked.append(change)
            continue
        if top not in known:
            exists = provider.has_directory(top)
            known[top] = None if exists is None else not exists
        marked.append(change.model_copy(update={"new_top_directory": known[top]}))
    return marked


def _continues(previous: FileChange, patch: FilePatch) -> bool:
    """Whether `patch` edits the file `previous` produced (rather than replacing it)."""
    return previous.post is not None and patch.status == "modified" and patch.error is None


def _apply_again(previous: FileChange, patch: FilePatch, max_fuzz: int) -> FileChange:
    """Apply a further diff of the same file on top of `previous`, then re-derive its lines.

    Line numbers from the first diff are stale once the second applies, so added and removed
    lines are recomputed from the final images.
    """
    applied = apply_file(previous.post or "", patch, max_fuzz)
    added, removed = _line_changes(previous.pre or "", applied.text)
    issues = [
        ApplyIssue(message=f"hunk {r.hunk} rejected: {r.reason}", line=r.line)
        for r in applied.rejections
    ]
    return previous.model_copy(
        update={
            "post": applied.text,
            "added": len(added),
            "removed": len(removed),
            "added_lines": added,
            "removed_lines": removed,
            "hunks": previous.hunks + len(patch.hunks),
            "rejected_hunks": previous.rejected_hunks + len(applied.rejections),
            "apply_issues": [*previous.apply_issues, *issues],
        }
    )


def _line_changes(pre: str, post: str) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    old, new = pre.split("\n"), post.split("\n")
    added: list[tuple[int, str]] = []
    removed: list[tuple[int, str]] = []
    matcher = difflib.SequenceMatcher(None, old, new, autojunk=False)
    for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            removed += [(i + 1, old[i].removesuffix("\r")) for i in range(old_start, old_end)]
        if tag in ("replace", "insert"):
            added += [(i + 1, new[i].removesuffix("\r")) for i in range(new_start, new_end)]
    return added, removed


def _decode(raw: bytes) -> str | None:
    """Text of a file, or `None` if it is binary. Undecodable bytes survive via surrogateescape."""
    if b"\x00" in raw:
        return None
    return raw.decode("utf-8", "surrogateescape")


def _materialise(patch: FilePatch, provider: PreImageProvider, max_fuzz: int) -> FileChange:
    change = FileChange(
        path=patch.path,
        old_path=patch.old_path if patch.old_path != patch.path else None,
        status=patch.status,
        added=patch.added,
        removed=patch.removed,
        is_python=patch.path.endswith(".py"),
        is_test=is_test_path(patch.path),
        hunks=len(patch.hunks),
    )
    if patch.error:
        return _unapplied(change, patch, patch.error)
    if patch.is_binary:
        if patch.binary_payload:
            return change.model_copy(update={"is_binary": True})
        reason = "binary change without content cannot be applied"
        return _unapplied(change, patch, reason, is_binary=True)
    issues: list[ApplyIssue] = []
    if patch.status == "added":
        pre = ""
        if provider.read(patch.path) is not None:
            issues.append(ApplyIssue(message="file already exists in the pre-image"))
    else:
        raw = provider.read(patch.old_path or patch.path, patch.old_blob)
        if raw is None:
            return _unapplied(change, patch, "pre-image not found")
        decoded = _decode(raw)
        if decoded is None:
            return _unapplied(change, patch, "pre-image is binary", is_binary=True)
        pre = decoded
    applied = apply_file(pre, patch, max_fuzz)
    issues += [
        ApplyIssue(message=f"hunk {r.hunk} rejected: {r.reason}", line=r.line)
        for r in applied.rejections
    ]
    if patch.status == "deleted" and applied.text and not applied.rejections:
        issues.append(ApplyIssue(message="deletion does not remove the whole file"))
    return change.model_copy(
        update={
            "pre": None if patch.status == "added" else pre,
            "post": None if patch.status == "deleted" else applied.text,
            "added_lines": applied.added_lines,
            "removed_lines": applied.removed_lines,
            "rejected_hunks": len(applied.rejections),
            "apply_issues": issues,
        }
    )


def _unapplied(
    change: FileChange, patch: FilePatch, reason: str, *, is_binary: bool = False
) -> FileChange:
    """A file whose diff could not be applied at all: every hunk counts as rejected, and its lines
    keep the numbers the hunk headers claim so line-based gates still see them."""
    added: list[tuple[int, str]] = []
    removed: list[tuple[int, str]] = []
    for hunk in patch.hunks:
        hunk_added, hunk_removed = claimed_lines(hunk)
        added += hunk_added
        removed += hunk_removed
    return change.model_copy(
        update={
            "is_binary": is_binary,
            "added_lines": added,
            "removed_lines": removed,
            "rejected_hunks": len(patch.hunks),
            "apply_issues": [ApplyIssue(message=reason)],
        }
    )
