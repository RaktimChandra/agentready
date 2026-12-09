"""Unified-diff parsing, and a pure-Python `patch` that applies file diffs to their pre-images.

Agent patches are messy: chat preambles before the first header, CRLF line endings, hunks whose
line counts do not add up, binary stubs, stale line numbers. Parsing splits the patch into one
section per file before handing each to `unidiff`, so damage stays confined to the file it occurs
in. Applying mirrors GNU `patch`: hunks are located by content (nearest offset first) and, failing
that, with up to `max_fuzz` context lines ignored at each edge.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from unidiff.errors import UnidiffParseError
from unidiff.patch import Hunk as UnidiffHunk
from unidiff.patch import PatchedFile, PatchSet

from agentready.models import FileStatus

_EXTENDED_HEADERS = (
    "index ",
    "old mode ",
    "new mode ",
    "new file mode ",
    "deleted file mode ",
    "similarity index ",
    "dissimilarity index ",
    "rename from ",
    "rename to ",
    "copy from ",
    "copy to ",
)
_INDEX_LINE = re.compile(r"^index ([0-9a-f]+)\.\.([0-9a-f]+)")
_GIT_HEADER_PATHS = re.compile(r"^diff --git a/(.+?) b/(.+)$")
_MAX_STRIPPED_CONTEXT = 3
_DEV_NULL = "/dev/null"
_PLAIN_HEADER_PATH = re.compile(r"^(?:---|\+\+\+) (?:[ab]/)?([^\t\n]+)")


@dataclass(frozen=True, slots=True)
class Hunk:
    """One `@@` block. `lines` holds `(kind, text)` pairs with kind in `" "`, `"-"`, `"+"`."""

    source_start: int
    source_length: int
    target_start: int
    target_length: int
    lines: tuple[tuple[str, str], ...]
    source_missing_newline: bool = False
    target_missing_newline: bool = False

    @property
    def source(self) -> list[str]:
        """Lines the hunk expects to find in the pre-image."""
        return [text for kind, text in self.lines if kind != "+"]


@dataclass(frozen=True, slots=True)
class FilePatch:
    """The diff of a single file, or the reason it could not be parsed (`error`)."""

    old_path: str | None
    new_path: str | None
    status: FileStatus
    hunks: tuple[Hunk, ...] = ()
    old_blob: str | None = None
    is_binary: bool = False
    binary_payload: bool = False
    error: str | None = None

    @property
    def path(self) -> str:
        """The post path, or the pre path for deletions."""
        return self.new_path or self.old_path or ""

    @property
    def added(self) -> int:
        return sum(kind == "+" for hunk in self.hunks for kind, _ in hunk.lines)

    @property
    def removed(self) -> int:
        return sum(kind == "-" for hunk in self.hunks for kind, _ in hunk.lines)


def parse_patch(text: str) -> list[FilePatch]:
    """Parse a unified diff (git or plain) into per-file patches; never raises."""
    lines = _split_lines(text.replace("\r\n", "\n"))
    starts = _section_starts(lines)
    if not starts:
        return []
    ends = [*starts[1:], len(lines)]
    files = []
    for start, end in zip(starts, ends, strict=True):
        files += _parse_section(lines[start:end], is_last=end == len(lines))
    return files


def _split_lines(text: str) -> list[str]:
    """Split on `\\n` only: `str.splitlines` would also break on form feeds and `\\u2028`."""
    parts = text.split("\n")
    lines = [part + "\n" for part in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1] + "\n")
    return lines


def _section_starts(lines: Sequence[str]) -> list[int]:
    """Indices where a file diff begins: `diff --git` lines, or bare `---`/`+++`/`@@` triples."""
    return [
        i
        for i, line in enumerate(lines)
        if line.startswith("diff --git ")
        or (_is_plain_header(lines, i) and not _follows_git_header(lines, i))
    ]


def _is_plain_header(lines: Sequence[str], i: int) -> bool:
    return (
        lines[i].startswith("--- ")
        and i + 2 < len(lines)
        and lines[i + 1].startswith("+++ ")
        and lines[i + 2].startswith("@@ ")
    )


def _follows_git_header(lines: Sequence[str], i: int) -> bool:
    j = i - 1
    while j >= 0 and lines[j].startswith(_EXTENDED_HEADERS):
        j -= 1
    return j >= 0 and lines[j].startswith("diff --git ")


def _parse_section(lines: list[str], *, is_last: bool) -> list[FilePatch]:
    try:
        patch_set = PatchSet(lines)
    except UnidiffParseError as exc:
        repaired = _restore_stripped_context(lines) if is_last else None
        if repaired is None:
            return [_unparseable(lines, str(exc))]
        patch_set = repaired
    # unidiff stops the header at "GIT binary patch", so the payload marker is found here.
    binary_payload = "GIT binary patch\n" in lines
    return [_convert(patched, binary_payload) for patched in patch_set]


def _restore_stripped_context(lines: list[str]) -> PatchSet | None:
    """Re-parse a patch whose final hunk lost trailing blank context lines.

    Prediction files often store `patch.strip()`, which deletes the last hunk's trailing blank
    context lines (a lone space each). GNU `patch` accepts such hunks, and so does the SWE-bench
    harness through it; restoring the blank lines makes the counts add up again. Only the end of
    the whole patch is repaired: a short hunk anywhere else is genuinely malformed.
    """
    for missing in range(1, _MAX_STRIPPED_CONTEXT + 1):
        try:
            return PatchSet([*lines, *[" \n"] * missing])
        except UnidiffParseError:
            continue
    return None


def _unparseable(lines: list[str], reason: str) -> FilePatch:
    """A placeholder for a file diff `unidiff` rejected, named from whatever header survives."""
    path = None
    if match := _GIT_HEADER_PATHS.match(lines[0].rstrip("\n")):
        path = match.group(2)
    else:
        for line in lines[:2]:
            if (match := _PLAIN_HEADER_PATH.match(line)) and match.group(1) != "/dev/null":
                path = match.group(1)
    return FilePatch(old_path=path, new_path=path, status="modified", error=f"malformed: {reason}")


def _convert(patched: PatchedFile, binary_payload: bool) -> FilePatch:
    header = [line.rstrip("\n") for line in patched.patch_info or []]
    status = _status(patched, header)
    return FilePatch(
        old_path=None if status == "added" else patched.source_file.removeprefix("a/"),
        new_path=None if status == "deleted" else patched.target_file.removeprefix("b/"),
        status=status,
        hunks=tuple(_convert_hunk(hunk) for hunk in patched),
        old_blob=_old_blob(header),
        is_binary=patched.is_binary_file,
        binary_payload=binary_payload and patched.is_binary_file,
    )


def _status(patched: PatchedFile, header: list[str]) -> FileStatus:
    """Whether the file is added, deleted, renamed or modified, from the headers only.

    unidiff also calls a file added when its only hunk is `@@ -0,0 ...`, but that is how git
    writes the first lines put into an existing *empty* file; only `new file mode` or a
    `/dev/null` source creates one (and symmetrically for deletions).
    """
    if patched.source_file == _DEV_NULL or any(h.startswith("new file mode") for h in header):
        return "added"
    if patched.target_file == _DEV_NULL or any(h.startswith("deleted file mode") for h in header):
        return "deleted"
    return "renamed" if patched.is_rename else "modified"


def _old_blob(header: list[str]) -> str | None:
    for line in header:
        if (match := _INDEX_LINE.match(line)) and match.group(1).strip("0"):
            return match.group(1)
    return None


def _convert_hunk(hunk: UnidiffHunk) -> Hunk:
    lines: list[tuple[str, str]] = []
    source_missing = target_missing = False
    for line in hunk:
        if line.line_type == "\\":
            previous = lines[-1][0] if lines else " "
            source_missing |= previous in " -"
            target_missing |= previous in " +"
        elif line.line_type in (" ", "-", "+"):
            # unidiff keeps a blank line that follows a complete hunk as type "", which is
            # separator whitespace between file diffs, not content.
            lines.append((line.line_type, line.value.removesuffix("\n")))
    return Hunk(
        source_start=hunk.source_start,
        source_length=hunk.source_length,
        target_start=hunk.target_start,
        target_length=hunk.target_length,
        lines=tuple(lines),
        source_missing_newline=source_missing,
        target_missing_newline=target_missing,
    )


@dataclass(frozen=True, slots=True)
class Rejection:
    """A hunk that matched nowhere in the pre-image. `line` is where the hunk claimed to apply."""

    hunk: int
    line: int
    reason: str


@dataclass(frozen=True, slots=True)
class Applied:
    """The result of applying one file diff.

    `added_lines` carries post-image line numbers for hunks that applied and the numbers the hunk
    header claimed for rejected ones, so line-based gates still see every line the patch adds.
    """

    text: str
    added_lines: list[tuple[int, str]]
    removed_lines: list[tuple[int, str]]
    rejections: list[Rejection]


@dataclass(frozen=True, slots=True)
class _Placement:
    start: int
    head_trim: int
    tail_trim: int


def apply_file(pre: str, patch: FilePatch, max_fuzz: int = 3) -> Applied:
    """Apply `patch` to the pre-image text `pre` (use `""` for added files).

    Line endings are compared modulo a trailing CR, and added lines inherit the pre-image's
    dominant line ending, so a patch generated on LF content still applies to a CRLF file.
    """
    pre_lines, pre_newline = _split_text(pre)
    crlf = sum(line.endswith("\r") for line in pre_lines) * 2 > len(pre_lines)
    keys = [line.removesuffix("\r") for line in pre_lines]
    finder = _Finder(keys, max_fuzz)
    out: list[str] = []
    added: list[tuple[int, str]] = []
    removed: list[tuple[int, str]] = []
    rejections: list[Rejection] = []
    cursor = offset = 0
    final_newline = pre_newline
    for number, hunk in enumerate(patch.hunks, start=1):
        placement = finder.locate(hunk, cursor, offset)
        if placement is None:
            rejections.append(Rejection(number, hunk.target_start, _rejection_reason(hunk, keys)))
            claimed_added, claimed_removed = claimed_lines(hunk)
            added.extend(claimed_added)
            removed.extend(claimed_removed)
            continue
        out.extend(pre_lines[cursor : placement.start])
        body = hunk.lines[placement.head_trim : len(hunk.lines) - placement.tail_trim]
        position = placement.start
        for kind, text in body:
            if kind == "+":
                out.append(text + "\r" if crlf else text)
                added.append((len(out), text))
                continue
            if kind == " ":
                out.append(pre_lines[position])
            else:
                removed.append((position + 1, keys[position]))
            position += 1
        offset = placement.start - placement.head_trim - _expected_start(hunk, 0)
        cursor = position
        if hunk.target_missing_newline:
            final_newline = False
        elif hunk.source_missing_newline:
            final_newline = True
    out.extend(pre_lines[cursor:])
    text = "\n".join(out) + ("\n" if out and final_newline else "")
    return Applied(text, added, removed, rejections)


def _split_text(text: str) -> tuple[list[str], bool]:
    """Lines without their `\\n` (a CR stays attached), and whether the text ends in a newline."""
    if not text:
        return [], True
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
        return lines, True
    return lines, False


def _expected_start(hunk: Hunk, offset: int) -> int:
    """0-based pre-image index where the hunk's source lines should begin.

    A hunk with no source lines (`@@ -N,0 ...`) inserts *after* line N, so it starts at index N.
    """
    base = hunk.source_start if hunk.source_length == 0 else hunk.source_start - 1
    return max(base + offset, 0)


def claimed_lines(hunk: Hunk) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """Added and removed lines numbered as the hunk header claims, for hunks that did not apply."""
    added: list[tuple[int, str]] = []
    removed: list[tuple[int, str]] = []
    source_line, target_line = hunk.source_start, hunk.target_start
    for kind, text in hunk.lines:
        if kind == "+":
            added.append((target_line, text))
            target_line += 1
        elif kind == "-":
            removed.append((source_line, text))
            source_line += 1
        else:
            source_line += 1
            target_line += 1
    return added, removed


def _rejection_reason(hunk: Hunk, keys: list[str]) -> str:
    if not keys and hunk.source:
        return "pre-image is empty but the hunk expects existing lines"
    return "context does not match the pre-image"


class _Finder:
    """Locates hunks in a pre-image, the way GNU `patch` does.

    For each fuzz level (0 first) the hunk's leading and trailing context is trimmed by up to that
    many lines, then the remaining source lines are searched for at every offset, nearest to the
    expected position first. Matches may not start before the end of the previous hunk.
    """

    def __init__(self, keys: list[str], max_fuzz: int) -> None:
        self._keys = keys
        self._max_fuzz = max_fuzz
        self._index: dict[str, list[int]] | None = None

    def locate(self, hunk: Hunk, cursor: int, offset: int) -> _Placement | None:
        source = hunk.source
        lead = _count_context(hunk.lines)
        trail = _count_context(hunk.lines[::-1])
        tried: set[tuple[int, int]] = set()
        for fuzz in range(self._max_fuzz + 1):
            head, tail = min(fuzz, lead), min(fuzz, trail)
            needle = source[head : len(source) - tail]
            if (head, tail) in tried or (source and not needle):
                continue
            tried.add((head, tail))
            expected = _expected_start(hunk, offset) + head
            start = self._search(needle, expected, cursor)
            if start is not None:
                return _Placement(start, head, tail)
        return None

    def _search(self, needle: list[str], expected: int, cursor: int) -> int | None:
        last = len(self._keys) - len(needle)
        if not needle:
            return min(max(expected, cursor), len(self._keys))
        candidates = [p for p in self._positions(needle[0]) if cursor <= p <= last]
        for start in sorted(candidates, key=lambda p: (abs(p - expected), p)):
            if self._keys[start : start + len(needle)] == needle:
                return start
        return None

    def _positions(self, line: str) -> list[int]:
        if self._index is None:
            self._index = {}
            for i, key in enumerate(self._keys):
                self._index.setdefault(key, []).append(i)
        return self._index.get(line, [])


def _count_context(lines: Sequence[tuple[str, str]]) -> int:
    count = 0
    for kind, _ in lines:
        if kind != " ":
            break
        count += 1
    return count
