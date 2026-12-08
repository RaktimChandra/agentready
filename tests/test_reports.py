"""Golden-file tests for the three report formats.

Regenerate the golden files after an intended output change with:
    AGENTREADY_UPDATE_GOLDEN=1 pytest tests/test_reports.py
"""

import json
import os

import pytest

from agentready.engine import check
from agentready.gates import GATES
from agentready.models import Finding, GateResult, Report
from agentready.providers import DirectoryProvider
from agentready.report import RENDERERS, Format, render_markdown, render_sarif
from tests.support import FIXTURES, PROJECT

GOLDEN = FIXTURES / "golden"
SUFFIXES: dict[Format, str] = {"json": "json", "markdown": "md", "sarif": "sarif"}


@pytest.fixture(scope="module")
def report() -> Report:
    patch = (GOLDEN / "patch.diff").read_text()
    return check(patch, DirectoryProvider(PROJECT), meta={"instance_id": "golden-1"})


@pytest.mark.parametrize("fmt", list(SUFFIXES))
def test_golden_output(report: Report, fmt: Format) -> None:
    rendered = RENDERERS[fmt](report)
    golden = GOLDEN / f"report.{SUFFIXES[fmt]}"
    if os.environ.get("AGENTREADY_UPDATE_GOLDEN"):
        golden.write_text(rendered)
    assert rendered == golden.read_text()


def test_json_round_trips(report: Report) -> None:
    assert Report.model_validate_json(RENDERERS["json"](report)) == report


def many_findings(count: int) -> Report:
    findings = [
        Finding(gate="AR-STYLE", severity="warn", message=f"style {i}", path="a.py", line=i + 1)
        for i in range(count)
    ]
    findings.append(Finding(gate="AR-STYLE", severity="info", message="note"))
    findings.append(Finding(gate="AR-LINT", severity="block", message="F821 x", path="b.py"))
    gates = [GateResult(gate="AR-LINT", status="fail"), GateResult(gate="AR-STYLE", status="warn")]
    gates[1] = gates[1].model_copy(update={"findings": findings})
    return Report(verdict="block", score=50, gates=gates)


def test_markdown_is_compact_and_ranks_blocking_findings_first() -> None:
    text = render_markdown(many_findings(14))
    bullets = [line for line in text.splitlines() if line.startswith("- ")]
    assert len(bullets) == 10
    assert bullets[0] == "- block AR-LINT `b.py` F821 x"
    assert "**Findings** (10 of 15)" in text
    assert "note" not in text
    assert text.splitlines()[0].startswith("**AgentReady: BLOCK** · score 50/100")


def test_sarif_structure(report: Report) -> None:
    document = json.loads(render_sarif(report))
    assert document["version"] == "2.1.0"
    (run,) = document["runs"]
    rules = run["tool"]["driver"]["rules"]
    assert [rule["id"] for rule in rules] == [gate.id for gate in GATES]
    for result in run["results"]:
        assert rules[result["ruleIndex"]]["id"] == result["ruleId"]
        assert result["level"] in {"error", "warning", "note"}
        for location in result.get("locations", []):
            region = location["physicalLocation"].get("region")
            assert region is None or region["startLine"] >= 1


def test_sarif_findings_without_a_path_have_no_location() -> None:
    empty = check("", DirectoryProvider(PROJECT))
    (result,) = json.loads(render_sarif(empty))["runs"][0]["results"]
    assert result["ruleId"] == "AR-APPLY" and "locations" not in result
