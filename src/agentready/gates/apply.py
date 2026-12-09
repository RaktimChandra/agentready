"""AR-APPLY: the patch must be non-empty and apply to the pre-images."""

from __future__ import annotations

from agentready.gates.base import Gate
from agentready.models import Finding, GateResult, PatchContext, Policy


class ApplyGate(Gate):
    id = "AR-APPLY"
    title = "Patch applies"
    kind = "hard"
    description = "Fails when the patch is empty or any hunk does not apply to the pre-images."

    def run(self, ctx: PatchContext, policy: Policy) -> GateResult:
        findings: list[Finding] = []
        if not ctx.files:
            findings.append(self.finding("block", "patch is empty: it changes no files"))
        for change in ctx.files:
            findings += [
                self.finding("block", issue.message, change.path, issue.line)
                for issue in change.apply_issues
            ]
            if change.is_binary and not change.apply_issues:
                findings.append(self.finding("info", "binary change not inspected", change.path))
        metrics = {
            "hunks": float(sum(change.hunks for change in ctx.files)),
            "rejected_hunks": float(sum(change.rejected_hunks for change in ctx.files)),
        }
        return self.result(findings, metrics)
