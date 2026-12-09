"""AR-SECURITY: the patch must not introduce high-signal flake8-bandit findings.

Only rules with few false positives are selected (shell injection, eval, pickle, unverified TLS,
SQL built from strings, hard-coded secrets...). Test files are exempt: fixtures legitimately hold
fake passwords and temporary paths. Policies can exempt path fragments per rule, such as S608
under `/db/`, where Django builds SQL from quoted identifiers by design.
"""

from __future__ import annotations

from agentready.gates.base import Gate
from agentready.gates.scratch import scratch_paths
from agentready.lint import matches, new_findings
from agentready.models import GateResult, PatchContext, Policy


class SecurityGate(Gate):
    id = "AR-SECURITY"
    title = "No new security smells"
    kind = "hard"
    description = (
        "Fails when ruff's flake8-bandit rules report a new high-signal finding in non-test code."
    )

    def run(self, ctx: PatchContext, policy: Policy) -> GateResult:
        tests = {change.path for change in ctx.files if change.is_test}
        skipped = tests | scratch_paths(ctx, policy)
        insecure = [
            f
            for f in new_findings(ctx, policy)
            if matches(f.rule, policy.security_rules)
            and f.path not in skipped
            and not _exempt(f.rule, f.path, policy)
        ]
        findings = [
            self.finding("block", f"{f.rule} {f.message}", f.path, f.line, f.rule) for f in insecure
        ]
        return self.result(findings, {"new_security": float(len(insecure))})


def _exempt(rule: str, path: str, policy: Policy) -> bool:
    """Whether the policy exempts `path` from `rule` (fragments match anywhere in `/path`)."""
    return any(fragment in f"/{path}" for fragment in policy.security_exempt_paths.get(rule, []))
