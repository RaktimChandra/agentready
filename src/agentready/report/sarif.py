"""SARIF 2.1.0 report: one run, one rule per gate, one result per finding."""

from __future__ import annotations

import json
import re
from typing import Any

from agentready import __version__
from agentready.gates import GATES
from agentready.models import Finding, Report

SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
_LEVELS = {"block": "error", "warn": "warning", "info": "note"}
_RULE_INDEX = {gate.id: index for index, gate in enumerate(GATES)}


def render_sarif(report: Report) -> str:
    run: dict[str, Any] = {
        "tool": {
            "driver": {
                "name": "AgentReady",
                "version": __version__,
                "informationUri": "https://github.com/RaktimChandra/agentready",
                "rules": [_rule(gate.id) for gate in GATES],
            }
        },
        "results": [_result(f) for gate in report.gates for f in gate.findings],
        "properties": {"verdict": report.verdict, "score": report.score},
    }
    document = {"$schema": SCHEMA, "version": "2.1.0", "runs": [run]}
    return json.dumps(document, indent=2) + "\n"


def _rule(gate_id: str) -> dict[str, Any]:
    gate = GATES[_RULE_INDEX[gate_id]]
    return {
        "id": gate.id,
        "name": re.sub(r"[^A-Za-z]", "", gate.title.title()),
        "shortDescription": {"text": gate.title},
        "fullDescription": {"text": gate.description},
        "defaultConfiguration": {"level": "error" if gate.kind == "hard" else "warning"},
        "properties": {"kind": gate.kind},
    }


def _result(finding: Finding) -> dict[str, Any]:
    result: dict[str, Any] = {
        "ruleId": finding.gate,
        "level": _LEVELS[finding.severity],
        "message": {"text": finding.message},
    }
    if finding.gate in _RULE_INDEX:
        result["ruleIndex"] = _RULE_INDEX[finding.gate]
    if finding.path:
        location: dict[str, Any] = {"artifactLocation": {"uri": finding.path}}
        if finding.line and finding.line > 0:
            location["region"] = {"startLine": finding.line}
        result["locations"] = [{"physicalLocation": location}]
    if finding.rule:
        result["properties"] = {"toolRule": finding.rule}
    return result
