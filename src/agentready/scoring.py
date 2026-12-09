"""Turn gate results into a verdict and a score."""

from __future__ import annotations

from collections.abc import Sequence

from agentready.gates import GATES
from agentready.models import GateResult, Policy, Verdict

_KINDS = {gate.id: gate.kind for gate in GATES}


def verdict(results: Sequence[GateResult]) -> Verdict:
    """`block` if a hard gate fails, `review` if any gate warns or a soft gate fails, else `ready`.

    AR-TESTS is the one gate that does both: editing a test only warns, losing an assertion fails.
    """
    if any(r.status == "fail" and _KINDS.get(r.gate) == "hard" for r in results):
        return "block"
    if any(r.status in ("warn", "fail") for r in results):
        return "review"
    return "ready"


def score(results: Sequence[GateResult], policy: Policy) -> float:
    """100 minus the policy's penalty for every gate that warned or failed, clipped to [0, 100]."""
    total = sum(policy.penalty(r.gate, r.status) for r in results)
    return min(100.0, max(0.0, 100.0 - total))
