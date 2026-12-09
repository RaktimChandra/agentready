"""Score every prediction (and every gold patch) with the engine.

Work is grouped by instance so the gold reference context is built once and shared
by all 76 submissions; instances are spread over worker processes. Each worker
keeps one ``git cat-file --batch`` process per repository alive for its lifetime.

Output: one row per (submission, instance) in ``scores.parquet`` plus a compact
``findings.jsonl`` (top findings per row) for the site's explorer.
"""

from __future__ import annotations

import json
import os
import random
import time
from collections import defaultdict
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from agentready.engine import Job, check, check_many
from agentready.models import Policy, Report
from agentready.providers import BlobProvider, GitTreeProvider

from . import corpus
from .dataset import repo_dir

MAX_FINDINGS = 25
SAMPLE_SEED = 20261209


@dataclass(frozen=True)
class Task:
    instance: dict[str, Any]
    predictions: list[tuple[str, str, bool]]  # (submission, patch, resolved)


def _row(
    submission: str, inst: dict[str, Any], resolved: bool, has_patch: bool, rep: Report, ms: float
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "submission": submission,
        "instance_id": inst["instance_id"],
        "repo": inst["repo"],
        "verified_instance": inst["verified"],
        "resolved": resolved,
        "has_patch": has_patch,
        "verdict": rep.verdict,
        "score": rep.score,
        "ms": ms,
    }
    for key, value in rep.stats.items():
        row[f"s_{key}"] = value
    for gate in rep.gates:
        gid = gate.gate.removeprefix("AR-").lower()
        row[f"g_{gid}"] = gate.status
        for key, value in gate.metrics.items():
            row[f"m_{gid}_{key}"] = value
    return row


def _findings(submission: str, iid: str, rep: Report) -> dict[str, Any]:
    items = [
        f.model_dump(exclude_none=True)
        for g in rep.gates
        for f in g.findings
        if f.severity != "info"
    ]
    items.sort(key=lambda f: (f["severity"] != "block", f.get("path") or "", f.get("line") or 0))
    return {"submission": submission, "instance_id": iid, "findings": items[:MAX_FINDINGS]}


def score_task(
    task: Task, repos_root: str, policy_name: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    inst = task.instance
    repo = str(repo_dir(Path(repos_root), inst["repo"]))
    policy = Policy.load(policy_name)
    # One set of git processes per instance, closed when it is done: caching them across
    # instances would leave hundreds of idle `git cat-file` processes per worker.
    base_tree = GitTreeProvider(repo, inst["base_commit"])
    provider = BlobProvider(repo, fallback=base_tree)
    gold_provider = GitTreeProvider(repo, inst["gold_base"])
    rows: list[dict[str, Any]] = []
    finds: list[dict[str, Any]] = []
    try:
        t = time.perf_counter()
        gold = check(
            inst["gold_patch"], gold_provider, None, policy, {"instance_id": inst["instance_id"]}
        )
        rows.append(_row("gold", inst, True, True, gold, (time.perf_counter() - t) * 1000))
        finds.append(_findings("gold", inst["instance_id"], gold))

        jobs = [
            Job(
                patch=patch,
                provider=provider,
                reference=inst["gold_patch"],
                reference_provider=gold_provider,
                meta={"submission": sub, "instance_id": inst["instance_id"]},
            )
            for sub, patch, _ in task.predictions
        ]
        t = time.perf_counter()
        for (sub, patch, resolved), rep in zip(
            task.predictions, check_many(jobs, policy), strict=True
        ):
            now = time.perf_counter()
            rows.append(_row(sub, inst, resolved, bool(patch.strip()), rep, (now - t) * 1000))
            finds.append(_findings(sub, inst["instance_id"], rep))
            t = now
    finally:
        for p in (provider, base_tree, gold_provider):
            p.close()
    return rows, finds


def tasks(
    raw: Path, instances_path: Path, limit: int | None = None, sample: int | None = None
) -> Iterator[Task]:
    instances = [json.loads(line) for line in instances_path.read_text().splitlines() if line]
    if sample:
        # A seeded random subset, stratified by nothing: policy sensitivity only needs the
        # relative movement of the headline numbers, not every instance.
        instances = random.Random(SAMPLE_SEED).sample(instances, min(sample, len(instances)))
    if limit:
        instances = instances[:limit]
    wanted = {i["instance_id"] for i in instances}
    preds: dict[str, list[tuple[str, str, bool]]] = defaultdict(list)
    for p in corpus.load_predictions(raw, wanted):
        preds[p.instance_id].append((p.submission, p.patch, p.resolved))
    for inst in instances:
        yield Task(inst, preds[inst["instance_id"]])


def run(
    raw: Path,
    instances_path: Path,
    repos_root: Path,
    out_dir: Path,
    policy_name: str = "default",
    workers: int | None = None,
    limit: int | None = None,
    sample: int | None = None,
) -> pd.DataFrame:
    out_dir.mkdir(parents=True, exist_ok=True)
    workers = workers or max(1, (os.cpu_count() or 2))
    rows: list[dict[str, Any]] = []
    findings_path = out_dir / f"gate-findings-{policy_name}.jsonl"
    started = time.perf_counter()
    with ProcessPoolExecutor(max_workers=workers) as pool, findings_path.open("w") as fh:
        futures = {
            pool.submit(score_task, t, str(repos_root), policy_name): t.instance["instance_id"]
            for t in tasks(raw, instances_path, limit, sample)
        }
        failed: list[str] = []
        for done, fut in enumerate(as_completed(futures), 1):
            try:
                r, f = fut.result()
            except Exception as exc:  # one bad instance must not lose the other 499
                failed.append(f"{futures[fut]}: {exc!r}")
                continue
            rows += r
            for item in f:
                fh.write(json.dumps(item) + "\n")
            if done % 25 == 0:
                rate = len(rows) / (time.perf_counter() - started)
                print(
                    f"{done}/{len(futures)} instances · {len(rows)} patches · {rate:.1f} patches/s",
                    flush=True,
                )
    if failed:
        (out_dir / f"failed-{policy_name}.txt").write_text("\n".join(failed) + "\n")
        print(f"{len(failed)} instances failed; see failed-{policy_name}.txt", flush=True)
    df = pd.DataFrame(rows).sort_values(["submission", "instance_id"]).reset_index(drop=True)
    df.to_parquet(out_dir / f"scores-{policy_name}.parquet", index=False)
    return df
