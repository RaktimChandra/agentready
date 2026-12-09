"""AR-LINT: the patch must not introduce correctness-class ruff findings."""

from __future__ import annotations

from agentready.gates.base import Gate
from agentready.gates.scratch import scratch_paths
from agentready.lint import correctness, new_findings, style
from agentready.models import GateResult, PatchContext, Policy


class LintGate(Gate):
    id = "AR-LINT"
    title = "No new lint errors"
    kind = "hard"
    description = (
        "Fails when ruff reports a new correctness finding (pyflakes F, E9, pylint errors PLE) "
        "on the post-image that the pre-image did not have."
    )

    def run(self, ctx: PatchContext, policy: Policy) -> GateResult:
        scratch = scratch_paths(ctx, policy)
        found = [f for f in new_findings(ctx, policy) if f.path not in scratch]
        errors = correctness(found, policy)
        findings = [
            self.finding("block", f"{f.rule} {f.message}", f.path, f.line, f.rule) for f in errors
        ]
        metrics = {
            "new_correctness": float(len(errors)),
            "new_style": float(len(style(found, policy))),
        }
        return self.result(findings, metrics)
