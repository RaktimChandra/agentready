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
from agentready.models import GateResult, PatchContext, Policy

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
    ".ds_store",
)
# Matched only at the repository root, where tests never belong in a real project layout.
ROOT_TEST_NAMES = ("test_*.py", "*_test.py")


class ScratchGate(Gate):
    id = "AR-SCRATCH"
    title = "No scratch files"
    kind = "hard"
    description = (
        "Fails when the patch adds reproduction scripts, debug files, editor or patch leftovers, "
        "notebooks, root-level test scripts, or a new top-level file the reference did not add."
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
    reasons: dict[str, str] = {}
    for change in ctx.files:
        if change.status != "added":
            continue
        reason = _scratch_reason(change.path)
        unexpected_toplevel = "/" not in change.path and change.path not in reference_added
        if reason is None and flag_new_toplevel and unexpected_toplevel:
            reason = "new top-level file the reference did not add"
        if reason:
            reasons[change.path] = reason
    return reasons


def _scratch_reason(path: str) -> str | None:
    name = PurePosixPath(path).name.lower()
    for pattern in SCRATCH_NAMES:
        if fnmatch(name, pattern):
            return f"scratch file (matches {pattern})"
    if "/" not in path:
        for pattern in ROOT_TEST_NAMES:
            if fnmatch(name, pattern):
                return f"test script at the repository root (matches {pattern})"
    return None
