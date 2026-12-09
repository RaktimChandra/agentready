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
        gold_row = _row("gold", inst, True, True, gold, (time.perf_counter() - t) * 1000)
        gold_row["verdict_abs"], gold_row["score_abs"] = gold.verdict, gold.score
        rows.append(gold_row)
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
            row = _row(sub, inst, resolved, bool(patch.strip()), rep, (now - t) * 1000)
            if resolved:
                # Gold has no reference of its own, so the gold-vs-agent comparison scores
                # resolved agent patches the same way: absolute thresholds, no reference.
                alone = check(patch, provider, None, policy, {"instance_id": inst["instance_id"]})
                row["verdict_abs"], row["score_abs"] = alone.verdict, alone.score
            rows.append(row)
            finds.append(_findings(sub, inst["instance_id"], rep))
            t = time.perf_counter()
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
    """Score all tasks, checkpointing after every instance.

    Rows and findings are appended to ``rows-<policy>.jsonl`` and
    ``gate-findings-<policy>.jsonl`` as each instance finishes, so an interrupted run
    resumes where it stopped; the parquet table is written once everything is scored.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    workers = workers or max(1, (os.cpu_count() or 2))
    rows_path = out_dir / f"rows-{policy_name}.jsonl"
    findings_path = out_dir / f"gate-findings-{policy_name}.jsonl"
    done = _done_instances(rows_path)
    todo = [
        t
        for t in tasks(raw, instances_path, limit, sample)
        if t.instance["instance_id"] not in done
    ]
    failed: list[str] = []
    started, scored = time.perf_counter(), 0
    with (
        ProcessPoolExecutor(max_workers=workers) as pool,
        rows_path.open("a") as rows_fh,
        findings_path.open("a") as find_fh,
    ):
        futures = {
            pool.submit(score_task, t, str(repos_root), policy_name): t.instance["instance_id"]
            for t in todo
        }
        for n, fut in enumerate(as_completed(futures), 1):
            try:
                rows, finds = fut.result()
            except Exception as exc:  # one bad instance must not lose the others
                failed.append(f"{futures[fut]}: {exc!r}")
                continue
            find_fh.writelines(json.dumps(item) + "\n" for item in finds)
            # Gold goes last: its presence marks the instance complete on resume.
            rows.sort(key=lambda r: r["submission"] == "gold")
            rows_fh.writelines(json.dumps(row) + "\n" for row in rows)
            rows_fh.flush()
            find_fh.flush()
            scored += len(rows)
            if n % 25 == 0:
                rate = scored / (time.perf_counter() - started)
                print(
                    f"{len(done) + n}/{len(done) + len(todo)} instances · {rate:.1f} patches/s",
                    flush=True,
                )
    if failed:
        (out_dir / f"failed-{policy_name}.txt").write_text("\n".join(failed) + "\n")
        print(f"{len(failed)} instances failed; see failed-{policy_name}.txt", flush=True)
    df = pd.read_json(rows_path, lines=True)
    df = df.drop_duplicates(["submission", "instance_id"], keep="last")
    df = df.sort_values(["submission", "instance_id"]).reset_index(drop=True)
    df.to_parquet(out_dir / f"scores-{policy_name}.parquet", index=False)
    return df


def _done_instances(rows_path: Path) -> set[str]:
    """Instances whose gold row was written: their submission rows were written with it."""
    if not rows_path.exists():
        return set()
    done = set()
    with rows_path.open() as fh:
        for line in fh:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:  # a line cut short by an interruption
                continue
            if row.get("submission") == "gold":
                done.add(row["instance_id"])
    return done
