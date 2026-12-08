"""Load the prediction corpus: patches, resolved labels and submission metadata.

Raw inputs (see docs/DATA.md for how to recreate them):

* ``preds/<submission>.jsonl`` — the submission's ``all_preds.jsonl``. Despite the
  name, a few submissions stored a single JSON object keyed by instance id, or a
  JSON array; all three shapes are accepted.
* ``results/<submission>.json`` — SWE-bench's evaluation summary; only the
  ``resolved`` list is used.
* ``meta/<submission>.yaml`` — leaderboard metadata (display name, org, flags).
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class Submission:
    id: str
    name: str
    date: str
    org: str
    agent: str
    model: str
    kind: str  # "rag" for retrieval baselines without tool use, else "agent"
    open_weights: bool
    open_source: bool
    checked: bool
    attempts: str


@dataclass(frozen=True)
class Prediction:
    submission: str
    instance_id: str
    patch: str
    resolved: bool


def _records(raw: str) -> list[dict[str, Any]]:
    text = raw.strip()
    if not text:
        return []
    if text[0] == "[":
        return [r for r in json.loads(text) if isinstance(r, dict)]
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        obj = None
    if isinstance(obj, dict):
        if "instance_id" in obj:
            return [obj]
        return [
            {"instance_id": k, **v} if isinstance(v, dict) else {"instance_id": k, "model_patch": v}
            for k, v in obj.items()
        ]
    out: list[dict[str, Any]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(rec, dict):
                out.append(rec)
    return out


def _submission(sub_id: str, meta: dict[str, Any]) -> Submission:
    info = meta.get("info") or {}
    tags = meta.get("tags") or {}
    system = tags.get("system") or {}
    agent = str(tags.get("agent") or "")
    models = tags.get("model") or []
    d = sub_id[:8]
    return Submission(
        id=sub_id,
        name=str(info.get("name") or sub_id),
        date=date(int(d[:4]), int(d[4:6]), int(d[6:8])).isoformat(),
        org=str(tags.get("org") or tags.get("agent_org") or ""),
        agent=agent,
        model=str(tags.get("model_display") or (models[0] if models else "")),
        kind="rag"
        if "rag" in agent.lower() or sub_id.split("_", 1)[1].startswith("rag_")
        else "agent",
        open_weights=bool(tags.get("os_model")),
        open_source=bool(tags.get("os_system")),
        checked=bool(tags.get("checked")),
        attempts=str(system.get("attempts") or ""),
    )


def load_submissions(raw_dir: Path) -> list[Submission]:
    subs = []
    for path in sorted((raw_dir / "preds").glob("*.jsonl")):
        meta_path = raw_dir / "meta" / f"{path.stem}.yaml"
        meta = yaml.safe_load(meta_path.read_text()) if meta_path.exists() else {}
        subs.append(_submission(path.stem, meta or {}))
    return subs


def load_predictions(raw_dir: Path, verified_ids: set[str]) -> Iterator[Prediction]:
    """Yield one prediction per (submission, verified instance).

    Instances a submission did not attempt, or attempted with an empty patch, are
    still yielded (with ``patch=""``) so that every rate is computed over all 500
    instances, exactly like the leaderboard.
    """
    for path in sorted((raw_dir / "preds").glob("*.jsonl")):
        sub = path.stem
        results = json.loads((raw_dir / "results" / f"{sub}.json").read_text() or "{}")
        resolved = set(results.get("resolved", []))
        patches: dict[str, str] = {}
        for rec in _records(path.read_text(encoding="utf-8", errors="replace")):
            iid = rec.get("instance_id")
            if iid in verified_ids:
                patches[iid] = str(rec.get("model_patch") or "")
        for iid in sorted(verified_ids):
            yield Prediction(sub, iid, patches.get(iid, ""), iid in resolved)


def load_verified_ids(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text().splitlines() if line.strip()]
