"""Run the engine over a sample of real SWE-bench predictions and summarise the outcome.

Reads the raw prediction files, the study's instance table (base commits and gold patches) and the
bare upstream repositories; reports apply rate, verdicts, gate outcomes, gate skips and timing.
Used to shake out crashes and wrong results on messy real-world diffs:

    python scripts/smoke_real_patches.py --per-file 40 --files 10
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agentready.engine import check
from agentready.models import Policy, Report
from agentready.providers import BlobProvider, GitTreeProvider

ROOT = Path(__file__).resolve().parent.parent


def load_predictions(path: Path) -> list[dict[str, Any]]:
    """Prediction files are JSON lines, a JSON array, or one object keyed by instance id."""
    text = path.read_text()
    if text.lstrip().startswith("["):
        rows = json.loads(text)
    else:
        try:
            rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        except json.JSONDecodeError:
            rows = json.loads(text)
    if isinstance(rows, dict):
        rows = list(rows.values())
    return [row for row in rows if isinstance(row, dict) and row.get("instance_id")]


def sample(files: list[Path], per_file: int, seed: int) -> list[tuple[str, dict[str, Any]]]:
    rng = random.Random(seed)
    chosen = []
    for path in files:
        rows = [r for r in load_predictions(path) if (r.get("model_patch") or "").strip()]
        chosen += [(path.stem, row) for row in rng.sample(rows, min(per_file, len(rows)))]
    return chosen


@dataclass
class Tally:
    timings: list[float] = field(default_factory=list)
    verdicts: Counter[str] = field(default_factory=Counter)
    outcomes: Counter[tuple[str, str]] = field(default_factory=Counter)
    skips: Counter[str] = field(default_factory=Counter)
    unapplied: list[tuple[str, str, list[str]]] = field(default_factory=list)

    def add(self, submission: str, instance_id: str, report: Report, seconds: float) -> None:
        self.timings.append(seconds)
        self.verdicts[report.verdict] += 1
        for gate in report.gates:
            self.outcomes[gate.gate, gate.status] += 1
            if gate.status == "skip":
                self.skips[f"{gate.gate}: {gate.findings[0].message}"] += 1
        apply = report.gates[0]
        if apply.status != "pass":
            messages = [f"{f.path}:{f.line} {f.message}" for f in apply.findings]
            self.unapplied.append((submission, instance_id, messages))

    def print(self, show: int) -> None:
        total = len(self.timings)
        print(f"patches: {total}")
        print(f"apply rate: {1 - len(self.unapplied) / total:.1%}")
        print(f"verdicts: {dict(self.verdicts)}")
        ms = sorted(t * 1000 for t in self.timings)
        print(
            f"time per patch: median {statistics.median(ms):.0f} ms, "
            f"p90 {ms[int(0.9 * total)]:.0f} ms, max {ms[-1]:.0f} ms"
        )
        for gate in dict.fromkeys(gate for gate, _ in self.outcomes):
            counts = {s: self.outcomes[gate, s] for s in ("pass", "warn", "fail", "skip")}
            flagged = (counts["warn"] + counts["fail"]) / total
            print(f"  {gate:14} {counts}  flagged {flagged:.1%}")
        for message, count in self.skips.most_common():
            print(f"skip x{count}: {message}")
        reasons = Counter(m.split(" ", 1)[1] for _, _, ms_ in self.unapplied for m in ms_)
        print("apply failures:", dict(reasons.most_common(8)))
        for submission, instance_id, messages in self.unapplied[:show]:
            print(f"--- {submission} {instance_id}: {messages[:3]}")


def run(
    by_instance: dict[str, list[tuple[str, dict[str, Any]]]],
    instances: dict[str, dict[str, Any]],
    repos: Path,
    policy: Policy,
) -> Tally:
    tally = Tally()
    for instance_id, rows in by_instance.items():
        instance = instances[instance_id]
        repo = repos / (instance["repo"].replace("/", "_") + ".git")
        base = instance["base_commit"]
        # Agent patches carry index hashes of the benchmark's base; the gold patch applies to the
        # upstream commit it was merged onto, so it reads from that tree.
        gold_base = instance.get("gold_base") or base
        with (
            BlobProvider(repo, GitTreeProvider(repo, base)) as provider,
            GitTreeProvider(repo, gold_base) as gold_provider,
        ):
            for submission, row in rows:
                started = time.perf_counter()
                report = check(
                    row["model_patch"],
                    provider,
                    instance.get("gold_patch"),
                    policy,
                    reference_provider=gold_provider,
                )
                tally.add(submission, instance_id, report, time.perf_counter() - started)
    return tally


def run_gold(instances: dict[str, dict[str, Any]], repos: Path, policy: Policy) -> Tally:
    """Score every gold patch on its own base, without a reference, as the study does."""
    tally = Tally()
    for instance_id, instance in instances.items():
        if not instance.get("gold_patch"):
            continue
        repo = repos / (instance["repo"].replace("/", "_") + ".git")
        with GitTreeProvider(repo, instance.get("gold_base") or instance["base_commit"]) as tree:
            started = time.perf_counter()
            report = check(instance["gold_patch"], tree, policy=policy)
            tally.add("gold", instance_id, report, time.perf_counter() - started)
    return tally


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--preds", type=Path, default=ROOT / "data/raw/preds")
    parser.add_argument("--instances", type=Path, default=ROOT / "data/work/instances.jsonl")
    parser.add_argument("--repos", type=Path, default=Path("/home/claude/repos"))
    parser.add_argument("--files", type=int, default=10, help="prediction files to sample from")
    parser.add_argument("--per-file", type=int, default=40)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--policy", default="default")
    parser.add_argument("--show", type=int, default=0, help="print N non-applying patches")
    parser.add_argument("--gold", action="store_true", help="score the gold patches instead")
    args = parser.parse_args()

    instances = {
        row["instance_id"]: row for row in map(json.loads, args.instances.read_text().splitlines())
    }
    if args.gold:
        run_gold(instances, args.repos, Policy.load(args.policy)).print(args.show)
        return
    all_files = sorted(args.preds.iterdir())
    step = max(1, len(all_files) // args.files)
    predictions = sample(all_files[::step][: args.files], args.per_file, args.seed)
    by_instance: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for submission, row in predictions:
        if row["instance_id"] in instances:
            by_instance[row["instance_id"]].append((submission, row))
    print(f"submissions: {sorted({submission for submission, _ in predictions})}")
    run(by_instance, instances, args.repos, Policy.load(args.policy)).print(args.show)


if __name__ == "__main__":
    main()
