"""AR-SCOPE: the patch should touch the source files the task needs, and no others."""

from __future__ import annotations

from agentready.gates.base import Gate
from agentready.models import Finding, GateResult, PatchContext, Policy


class ScopeGate(Gate):
    id = "AR-SCOPE"
    title = "Focused scope"
    kind = "soft"
    description = (
        "Warns for each non-test file the reference patch does not touch; without a reference, "
        "warns when more than max_files non-test files change."
    )

    def run(self, ctx: PatchContext, policy: Policy) -> GateResult:
        sources = [change for change in ctx.files if not change.is_test]
        findings: list[Finding] = []
        if ctx.reference is not None:
            expected = {path for f in ctx.reference.files for path in (f.path, f.pre_path)}
            extra = [c for c in sources if c.path not in expected and c.pre_path not in expected]
            findings = [
                self.finding("warn", "touches a file the reference patch does not", c.path)
                for c in extra
            ]
            extra_count = len(extra)
        else:
            extra_count = max(0, len(sources) - policy.max_files)
            if extra_count:
                message = f"touches {len(sources)} non-test files, more than {policy.max_files}"
                findings.append(self.finding("warn", message))
        metrics = {"extra_files": float(extra_count), "files_touched": float(len(sources))}
        return self.result(findings, metrics)
