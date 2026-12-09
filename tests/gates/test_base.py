from agentready.gates import GATES
from agentready.gates.base import Gate
from agentready.models import GateResult, PatchContext, Policy


class Exploding(Gate):
    id = "AR-TEST"
    title = "Explodes"
    kind = "soft"
    description = "Always raises."

    def run(self, ctx: PatchContext, policy: Policy) -> GateResult:
        raise RuntimeError("boom")


def test_internal_errors_become_skips() -> None:
    result = Exploding().evaluate(PatchContext(files=[]), Policy.load())
    assert result.status == "skip"
    assert result.findings[0].severity == "info"
    assert "RuntimeError: boom" in result.findings[0].message


def test_status_follows_the_most_severe_finding() -> None:
    gate = Exploding()
    info = gate.finding("info", "note")
    warn = gate.finding("warn", "hmm")
    block = gate.finding("block", "no")
    assert gate.result([], {}).status == "pass"
    assert gate.result([info], {}).status == "pass"
    assert gate.result([info, warn], {}).status == "warn"
    assert gate.result([warn, block], {}).status == "fail"


def test_registry_ids_are_unique_and_described() -> None:
    ids = [gate.id for gate in GATES]
    assert len(ids) == len(set(ids))
    assert all(gate.title and gate.description and gate.kind in ("hard", "soft") for gate in GATES)


def test_every_gate_has_a_penalty_in_every_policy() -> None:
    for name in Policy.bundled():
        assert {gate.id for gate in GATES} <= set(Policy.load(name).penalties)
