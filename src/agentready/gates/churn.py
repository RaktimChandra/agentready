"""AR-CHURN: the patch should not be much larger than the change the task needs.

Only non-test lines count: writing tests is good practice and should not read as bloat, and the
study's reference patches (the merged fixes) exclude tests by construction.
"""

from __future__ import annotations

from agentready.gates.base import Gate
from agentready.models import Finding, GateResult, PatchContext, Policy


def source_churn(ctx: PatchContext) -> int:
    """Added plus removed lines over non-test files."""
    return sum(change.added + change.removed for change in ctx.files if not change.is_test)


class ChurnGate(Gate):
    id = "AR-CHURN"
    title = "Proportionate size"
    kind = "soft"
    description = (
        "Warns when changed non-test lines exceed churn_ratio x the reference's (and churn_min); "
        "without a reference, when they exceed churn_max."
    )

    def run(self, ctx: PatchContext, policy: Policy) -> GateResult:
        churn = source_churn(ctx)
        findings: list[Finding] = []
        ratio = 0.0
        if ctx.reference is not None:
            reference = source_churn(ctx.reference)
            ratio = churn / max(reference, 1)
            if churn > policy.churn_min and ratio > policy.churn_ratio:
                message = (
                    f"changes {churn} non-test lines, {ratio:.1f}x the reference's {reference} "
                    f"(limit {policy.churn_ratio:g}x)"
                )
                findings.append(self.finding("warn", message))
        elif churn > policy.churn_max:
            message = f"changes {churn} non-test lines, more than {policy.churn_max}"
            findings.append(self.finding("warn", message))
        return self.result(findings, {"churn": float(churn), "churn_ratio": round(ratio, 4)})
