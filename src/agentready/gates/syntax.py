"""AR-SYNTAX: every Python post-image must parse, unless its pre-image did not either."""

from __future__ import annotations

from agentready.gates.base import Gate
from agentready.models import Finding, GateResult, PatchContext, Policy
from agentready.pysource import parse_module, syntax_error


class SyntaxGate(Gate):
    id = "AR-SYNTAX"
    title = "Python parses"
    kind = "hard"
    description = "Fails when a Python file that parsed before the patch no longer parses after it."

    def run(self, ctx: PatchContext, policy: Policy) -> GateResult:
        findings: list[Finding] = []
        checked = 0
        for change in ctx.files:
            if not change.is_python or change.post is None:
                continue
            checked += 1
            if parse_module(change.post) is not None:
                continue
            if change.pre is not None and parse_module(change.pre) is None:
                continue
            error = syntax_error(change.post)
            reason = error.msg if error else "unknown error"
            line = error.lineno if error else None
            findings.append(self.finding("block", f"syntax error: {reason}", change.path, line))
        return self.result(findings, {"files_checked": float(checked)})
