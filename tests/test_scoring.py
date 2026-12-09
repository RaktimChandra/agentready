import pytest

from agentready.models import GateResult, GateStatus, Policy
from agentready.scoring import score, verdict


def results(**statuses: GateStatus) -> list[GateResult]:
    return [GateResult(gate=gate.replace("_", "-"), status=s) for gate, s in statuses.items()]


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        ({"AR_APPLY": "pass", "AR_SCOPE": "pass"}, "ready"),
        ({"AR_APPLY": "pass", "AR_LINT": "skip"}, "ready"),
        ({"AR_SCOPE": "warn"}, "review"),
        ({"AR_TESTS": "warn"}, "review"),
        ({"AR_TESTS": "fail", "AR_SCOPE": "warn"}, "block"),
        ({"AR_LINT": "fail"}, "block"),
        ({"AR_CHURN": "fail"}, "review"),
    ],
)
def test_verdict(statuses: dict[str, GateStatus], expected: str) -> None:
    assert verdict(results(**statuses)) == expected


def test_score_subtracts_policy_penalties() -> None:
    policy = Policy.load()
    assert score(results(AR_APPLY="pass"), policy) == 100
    assert score(results(AR_SCOPE="warn", AR_STYLE="warn"), policy) == 85
    assert score(results(AR_TESTS="fail", AR_LINT="fail", AR_SKIP="skip"), policy) == 30


def test_score_is_clipped_at_zero() -> None:
    assert score(results(AR_APPLY="fail", AR_SYNTAX="fail"), Policy.load()) == 0


def test_policies_weigh_the_same_result_differently() -> None:
    found = results(AR_SCOPE="warn")
    assert score(found, Policy.load("strict")) < score(found, Policy.load("lenient"))
