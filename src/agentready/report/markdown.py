"""Markdown report, sized for a pull-request comment.

One verdict line, one table with a row per gate, and at most ten findings, most severe first,
each pointing at `path:line`. Informational findings are left out: a PR comment is read by people
deciding whether to merge, and notes that change nothing are noise there.
"""

from __future__ import annotations

from agentready.gates import GATES
from agentready.models import Finding, Report

MAX_FINDINGS = 10
_TITLES = {gate.id: gate.title for gate in GATES}
_GATE_ORDER = {gate.id: index for index, gate in enumerate(GATES)}
_SEVERITY_ORDER = {"block": 0, "warn": 1, "info": 2}
_STATUS = {"pass": "pass", "warn": "warn", "fail": "**fail**", "skip": "skip"}


def render_markdown(report: Report) -> str:
    lines = [_verdict_line(report), "", "| Gate | Check | Result | Findings |", "|---|---|---|---|"]
    for gate in report.gates:
        count = sum(f.severity != "info" for f in gate.findings)
        title = _TITLES.get(gate.gate, "")
        lines.append(f"| {gate.gate} | {title} | {_STATUS[gate.status]} | {count or ''} |")
    findings = _ranked(report)
    if findings:
        shown = findings[:MAX_FINDINGS]
        lines += ["", f"**Findings** ({len(shown)} of {len(findings)})", ""]
        lines += [_finding_line(finding) for finding in shown]
    return "\n".join(lines) + "\n"


def _verdict_line(report: Report) -> str:
    stats = report.stats
    size = (
        f"{stats.get('files', 0):.0f} files, "
        f"+{stats.get('added', 0):.0f} -{stats.get('removed', 0):.0f}"
    )
    policy = report.meta.get("policy", "default")
    return (
        f"**AgentReady: {report.verdict.upper()}** · score {report.score:.0f}/100 · {size} · "
        f"policy `{policy}`"
    )


def _ranked(report: Report) -> list[Finding]:
    findings = [f for gate in report.gates for f in gate.findings if f.severity != "info"]
    return sorted(
        findings,
        key=lambda f: (_SEVERITY_ORDER[f.severity], _GATE_ORDER.get(f.gate, 99), f.path or ""),
    )


def _finding_line(finding: Finding) -> str:
    where = ""
    if finding.path:
        where = f" `{finding.path}:{finding.line}`" if finding.line else f" `{finding.path}`"
    message = " ".join(finding.message.split())
    return f"- {finding.severity} {finding.gate}{where} {message}"
