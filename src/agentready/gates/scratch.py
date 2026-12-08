"""AR-SCRATCH: the patch must not add scratch artefacts an agent left behind."""

from __future__ import annotations

from fnmatch import fnmatch
from pathlib import PurePosixPath

from agentready.gates.base import Gate
from agentready.models import Finding, GateResult, PatchContext, Policy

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
        reference_added = {
            change.path
            for change in (ctx.reference.files if ctx.reference else [])
            if change.status == "added"
        }
        findings: list[Finding] = []
        for change in ctx.files:
            if change.status != "added":
                continue
            reason = _scratch_reason(change.path)
            unexpected_toplevel = "/" not in change.path and change.path not in reference_added
            if reason is None and policy.flag_new_toplevel and unexpected_toplevel:
                reason = "new top-level file the reference did not add"
            if reason:
                findings.append(self.finding("block", f"adds {reason}", change.path))
        return self.result(findings, {"scratch_files": float(len(findings))})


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
