import pytest

from agentready import engine
from agentready.context import build_context
from agentready.engine import Job, check, check_many
from agentready.models import Policy
from agentready.providers import DirectoryProvider
from tests.support import PROJECT, MemoryProvider, gate_diff

SPEC_ORDER = [
    "AR-APPLY",
    "AR-SYNTAX",
    "AR-SCRATCH",
    "AR-TESTS",
    "AR-DEBUG",
    "AR-LINT",
    "AR-SECURITY",
    "AR-COMPLEXITY",
    "AR-SCOPE",
    "AR-CHURN",
    "AR-STYLE",
    "AR-API",
]


def test_clean_patch_is_ready() -> None:
    report = check(gate_diff("clean"), DirectoryProvider(PROJECT), meta={"instance_id": "x-1"})
    assert report.verdict == "ready"
    assert report.score == 100
    assert [g.gate for g in report.gates] == SPEC_ORDER
    assert all(g.status == "pass" for g in report.gates)
    assert report.meta == {"policy": "default", "instance_id": "x-1"}
    assert report.stats["files"] == 1 and report.stats["churn"] == 1


@pytest.mark.parametrize(
    ("case", "verdict", "failing"),
    [
        ("scratch_reproduce", "block", {"AR-SCRATCH"}),
        ("tests_modify_existing", "review", {"AR-TESTS"}),
        ("tests_edit_existing", "ready", set()),
        ("lint_undefined_name", "block", {"AR-LINT"}),
        ("apply_empty", "block", {"AR-APPLY"}),
    ],
)
def test_verdicts(case: str, verdict: str, failing: set[str]) -> None:
    report = check(gate_diff(case), DirectoryProvider(PROJECT))
    assert report.verdict == verdict
    assert {g.gate for g in report.gates if g.status in ("warn", "fail")} == failing


def test_policy_changes_the_outcome() -> None:
    lenient = check(
        gate_diff("style_todo"), DirectoryProvider(PROJECT), policy=Policy.load("lenient")
    )
    default = check(gate_diff("style_todo"), DirectoryProvider(PROJECT))
    assert (lenient.verdict, default.verdict) == ("ready", "review")
    assert lenient.meta["policy"] == "lenient"


def test_check_many_matches_check_and_reuses_references(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = DirectoryProvider(PROJECT)
    cases = ["scope_extra_file", "churn_large", "clean"]
    reference = gate_diff("reference_core_only")
    built: list[str] = []
    real_build_files = engine.build_files

    def counting_build_files(text: str, *args: object) -> object:
        built.append(text)
        return real_build_files(text, *args)  # type: ignore[arg-type]

    monkeypatch.setattr(engine, "build_files", counting_build_files)
    jobs = [Job(gate_diff(case), provider, reference, {"case": case}) for case in cases]
    reports = list(check_many(jobs))
    assert built.count(reference) == 1
    assert len(built) == len(cases) + 1
    for case, report in zip(cases, reports, strict=True):
        assert report == check(gate_diff(case), provider, reference, meta={"case": case})


def test_reference_can_use_its_own_provider() -> None:
    reference = gate_diff("reference_core_only")
    empty = MemoryProvider({})
    # The patch's provider lacks pkg/core.py, so the reference only applies with its own provider.
    report = check(
        gate_diff("scratch_nested_module"),
        empty,
        reference,
        reference_provider=DirectoryProvider(PROJECT),
    )
    assert report.gates[0].status == "pass"
    without = build_context(gate_diff("scratch_nested_module"), empty, reference)
    assert without.reference is not None
    assert without.reference.files[0].apply_issues
    with_own = build_context(
        gate_diff("scratch_nested_module"),
        empty,
        reference,
        reference_provider=DirectoryProvider(PROJECT),
    )
    assert with_own.reference is not None
    assert with_own.reference.files[0].apply_issues == []
    jobs = [
        Job(gate_diff("clean"), empty, reference, reference_provider=DirectoryProvider(PROJECT))
    ]
    (batched,) = check_many(jobs)
    assert batched.gates[0].status == "fail"  # the patch itself still lacks its pre-image
