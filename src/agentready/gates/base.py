"""The contract every gate implements."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar, Literal

from agentready.models import Finding, GateResult, PatchContext, Policy, Severity


class Gate(ABC):
    """A deterministic check of one merge-readiness property.

    Status follows from the findings: any `block` finding fails the gate, any `warn` finding makes
    it warn. Hard gates emit `block` findings and soft gates `warn` findings, so a failed gate
    always means a blocked patch and scoring never needs to know which gate is which.
    """

    id: ClassVar[str]
    title: ClassVar[str]
    kind: ClassVar[Literal["hard", "soft"]]
    description: ClassVar[str]

    def evaluate(self, ctx: PatchContext, policy: Policy) -> GateResult:
        """Run the gate; an internal error becomes `skip` so one bug cannot sink a whole batch."""
        try:
            return self.run(ctx, policy)
        except Exception as exc:
            message = f"gate skipped after an internal error: {type(exc).__name__}: {exc}"
            return GateResult(gate=self.id, status="skip", findings=[self.finding("info", message)])

    @abstractmethod
    def run(self, ctx: PatchContext, policy: Policy) -> GateResult:
        """The gate's logic; may raise, `evaluate` turns that into a skip."""

    def finding(
        self,
        severity: Severity,
        message: str,
        path: str | None = None,
        line: int | None = None,
        rule: str | None = None,
    ) -> Finding:
        return Finding(
            gate=self.id, severity=severity, message=message, path=path, line=line, rule=rule
        )

    def result(self, findings: list[Finding], metrics: dict[str, float]) -> GateResult:
        severities = {finding.severity for finding in findings}
        status: Literal["pass", "warn", "fail"] = "pass"
        if "block" in severities:
            status = "fail"
        elif "warn" in severities:
            status = "warn"
        return GateResult(gate=self.id, status=status, findings=findings, metrics=metrics)
