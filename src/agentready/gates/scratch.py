"""AR-SCRATCH: the patch must not add scratch artefacts an agent left behind.

A scratch file is judged here and only here: the other gates skip the files this gate flags, so a
leftover `reproduce.py` is not counted again as debug prints, lint, security smells, extra scope,
churn and style. The patch is blocked either way; what changes is that per-gate prevalence
measures each problem once.
"""

from __future__ import annotations

from fnmatch import fnmatch
from pathlib import PurePosixPath

from agentready.gates.base import Gate
from agentready.models import FileChange, GateResult, PatchContext, Policy

# Matched against the lower-cased file name, wherever the file lives.
SCRATCH_NAMES = (
    "reproduce*.py",
    "repro*.py",
    "debug*.py",
    "scratch*",
    "*.orig",
    "*.rej",
    "*.bak",
    "*.log",
    "*.ipynb",
    "*.pyc",
    ".ds_store",
)
# Top-level directories that only ever hold generated or throw-away content. Flagged when the
# directory is new to the repository (or when the provider cannot tell).
SCRATCH_DIRECTORIES = (
    "test_project",
    "testproject",
    "build",
    "dist",
    "tmp",
    "scratch",
    "*.egg-info",
    "venv",
    ".venv",
    "__pycache__",
)
# Matched only at the repository root, where tests never belong in a real project layout.
ROOT_TEST_NAMES = ("test_*.py", "*_test.py")


class ScratchGate(Gate):
    id = "AR-SCRATCH"
    title = "No scratch files"
    kind = "hard"
    description = (
        "Fails when the patch adds reproduction scripts, debug files, editor or patch leftovers, "
        "notebooks, compiled files, root-level test scripts, files in a new scratch-like "
        "top-level directory, or a new top-level file or directory the reference did not add."
    )

    def run(self, ctx: PatchContext, policy: Policy) -> GateResult:
        findings = [
            self.finding("block", f"adds {reason}", path)
            for path, reason in _scratch_reasons(ctx, policy).items()
        ]
        return self.result(findings, {"scratch_files": float(len(findings))})


def scratch_paths(ctx: PatchContext, policy: Policy) -> frozenset[str]:
    """Paths AR-SCRATCH flags, which the other gates leave out."""
    return frozenset(_scratch_reasons(ctx, policy))


def _scratch_reasons(ctx: PatchContext, policy: Policy) -> dict[str, str]:
    return ctx.memo(
        f"scratch {policy.flag_new_toplevel}", lambda: _find_scratch(ctx, policy.flag_new_toplevel)
    )


def _find_scratch(ctx: PatchContext, flag_new_toplevel: bool) -> dict[str, str]:
    reference_added = {
        change.path
        for change in (ctx.reference.files if ctx.reference else [])
        if change.status == "added"
    }
    reference_dirs = {path.partition("/")[0] for path in reference_added if "/" in path}
    reasons: dict[str, str] = {}
    for change in ctx.files:
        if change.status != "added":
            continue
        reason = _scratch_reason(change.path) or _directory_reason(change, reference_dirs)
        unexpected = change.path not in reference_added
        if reason is None and flag_new_toplevel and unexpected:
            reason = _new_toplevel_reason(change, reference_dirs)
        if reason:
            reasons[change.path] = reason
    return reasons


def _directory_reason(change: FileChange, reference_dirs: set[str]) -> str | None:
    """A file under a new top-level directory that only ever holds throw-away content."""
    top, _, rest = change.path.partition("/")
    if not rest or change.new_top_directory is False or top in reference_dirs:
        return None
    for pattern in SCRATCH_DIRECTORIES:
        if fnmatch(top.lower(), pattern):
            return f"file in scratch directory {top}/ (matches {pattern})"
    return None


def _new_toplevel_reason(change: FileChange, reference_dirs: set[str]) -> str | None:
    top, _, rest = change.path.partition("/")
    if not rest:
        return "new top-level file the reference did not add"
    if change.new_top_directory and top not in reference_dirs:
        return f"file in new top-level directory {top}/ the reference did not add"
    return None


def _scratch_reason(path: str) -> str | None:
    parts = PurePosixPath(path).parts
    if "__pycache__" in parts:
        return "compiled file (in __pycache__)"
    name = parts[-1].lower()
    for pattern in SCRATCH_NAMES:
        if fnmatch(name, pattern):
            return f"scratch file (matches {pattern})"
    if "/" not in path:
        for pattern in ROOT_TEST_NAMES:
            if fnmatch(name, pattern):
                return f"test script at the repository root (matches {pattern})"
    return None
