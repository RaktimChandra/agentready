"""AR-STYLE: added code should not bring new style findings, commented-out code or TODOs."""

from __future__ import annotations

import re
from collections import Counter

from agentready.gates.base import Gate
from agentready.gates.scratch import scratch_paths
from agentready.lint import COMMENTED_OUT_CODE, LintFinding, new_findings, style
from agentready.models import Finding, GateResult, PatchContext, Policy, Severity

_MARKER = re.compile(r"\b(TODO|FIXME|XXX|HACK)\b")


class StyleGate(Gate):
    id = "AR-STYLE"
    title = "Clean style"
    kind = "soft"
    description = (
        "Warns when added lines introduce new ruff style findings, commented-out code, or "
        "TODO/FIXME/XXX/HACK markers beyond the policy's allowance."
    )

    def run(self, ctx: PatchContext, policy: Policy) -> GateResult:
        scratch = scratch_paths(ctx, policy)
        found = [f for f in new_findings(ctx, policy) if f.path not in scratch]
        styled = style(found, policy)
        commented = [f for f in found if f.rule == COMMENTED_OUT_CODE]
        markers = [marker for marker in _new_markers(ctx) if marker[0] not in scratch]
        findings = [
            *self._report(styled, policy.style_max_new),
            *self._report(commented, policy.style_max_commented),
        ]
        severity: Severity = "warn" if len(markers) > policy.style_max_todo else "info"
        findings += [
            self.finding(severity, f"adds {marker} marker", path, line)
            for path, line, marker in markers
        ]
        metrics = {
            "new_style": float(len(styled)),
            "commented_code": float(len(commented)),
            "todo_markers": float(len(markers)),
        }
        return self.result(findings, metrics)

    def _report(self, found: list[LintFinding], allowance: int) -> list[Finding]:
        """Each finding warns once their number exceeds the allowance; until then it informs."""
        severity: Severity = "warn" if len(found) > allowance else "info"
        return [
            self.finding(severity, f"{f.rule} {f.message}", f.path, f.line, f.rule) for f in found
        ]


def _new_markers(ctx: PatchContext) -> list[tuple[str, int, str]]:
    """Markers on added lines, minus those on removed lines with the same text (moved code)."""
    found = []
    for change in ctx.files:
        removed = Counter(" ".join(text.split()) for _, text in change.removed_lines)
        for line, text in change.added_lines:
            match = _MARKER.search(text)
            if match is None:
                continue
            key = " ".join(text.split())
            if removed[key] > 0:
                removed[key] -= 1
            else:
                found.append((change.path, line, match.group(1)))
    return found
