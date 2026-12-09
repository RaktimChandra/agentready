"""``agentready study …`` — the reproducible pipeline, one command per stage."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Annotated, Any

import typer

app = typer.Typer(
    help="Rebuild the SWE-bench merge-readiness study end to end.", no_args_is_help=True
)

Raw = Annotated[Path, typer.Option(help="Raw inputs: preds/, results/, meta/, verified_ids.txt")]
Repos = Annotated[Path, typer.Option(help="Directory of bare upstream clones")]
Work = Annotated[Path, typer.Option(help="Working directory for study outputs")]
POLICIES = ("lenient", "default", "strict")


@app.command()
def fetch(
    raw: Raw = Path("data/raw"),
    repos: Repos = Path("data/repos"),
    experiments: Path = Path("data/experiments"),
) -> None:
    """Recover predictions from SWE-bench/experiments history and clone the 12 repositories."""
    from . import fetch as f

    n = f.recover(f.clone_experiments(experiments), raw)
    typer.echo(f"recovered {n} submissions into {raw}")
    f.clone_repos(repos)
    typer.echo(f"repositories ready in {repos}")


@app.command("build-dataset")
def build_dataset(
    raw: Raw = Path("data/raw"), repos: Repos = Path("data/repos"), work: Work = Path("data/work")
) -> None:
    """Rebuild the 500 instances (base commit, gold patch, test patch) from git."""
    from . import corpus, dataset

    ids = corpus.load_verified_ids(raw / "verified_ids.txt")
    patches: dict[str, list[str]] = defaultdict(list)
    for p in corpus.load_predictions(raw, set(ids)):
        if p.patch:
            patches[p.instance_id].append(p.patch)
    n = dataset.write_jsonl(dataset.build_all(ids, patches, repos), work / "instances.jsonl")
    typer.echo(f"wrote {n} instances to {work / 'instances.jsonl'}")


@app.command()
def score(
    raw: Raw = Path("data/raw"),
    repos: Repos = Path("data/repos"),
    work: Work = Path("data/work"),
    policy: Annotated[list[str], typer.Option(help="Policies to run")] = list(POLICIES),  # noqa: B006
    workers: int = 0,
    limit: int = 0,
    sample: Annotated[int, typer.Option(help="Score a seeded random subset of instances")] = 0,
) -> None:
    """Run the engine on every prediction and gold patch, once per policy."""
    from . import run

    for name in policy:
        df = run.run(
            raw,
            work / "instances.jsonl",
            repos,
            work,
            name,
            workers or None,
            limit or None,
            sample or None,
        )
        typer.echo(f"[{name}] scored {len(df)} patches")


@app.command()
def analyse(raw: Raw = Path("data/raw"), work: Work = Path("data/work")) -> None:
    """Compute every statistic the site and README quote, per policy."""
    import pandas as pd

    from . import analyse as a
    from . import corpus

    subs = corpus.load_submissions(raw)
    sens = work / "sensitivity"
    full = work / "scores-default.parquet"
    if (sens / "scores-strict.parquet").exists() and full.exists():
        # Restrict the full default run to the sensitivity sample so all three
        # policies are compared on exactly the same instances.
        sample = set(
            pd.read_parquet(sens / "scores-strict.parquet", columns=["instance_id"])["instance_id"]
        )
        df = pd.read_parquet(full)
        df[df["instance_id"].isin(sample)].to_parquet(sens / "scores-default.parquet", index=False)
        for name in POLICIES:
            path = sens / f"scores-{name}.parquet"
            if path.exists():
                a.write(
                    a.analyse(pd.read_parquet(path), subs, name), sens / f"findings-{name}.json"
                )
    for name in POLICIES:
        path = work / f"scores-{name}.parquet"
        if path.exists():
            a.write(a.analyse(pd.read_parquet(path), subs, name), work / f"findings-{name}.json")
            typer.echo(f"[{name}] findings written")


@app.command()
def export(
    raw: Raw = Path("data/raw"),
    repos: Repos = Path("data/repos"),
    work: Work = Path("data/work"),
    out: Annotated[Path, typer.Option(help="Site data directory")] = Path("site/public/data"),
    policy: str = "default",
) -> None:
    """Write the site's JSON files from the study outputs."""
    import pandas as pd

    from . import analyse as a
    from . import corpus
    from . import export as e

    findings = json.loads((work / f"findings-{policy}.json").read_text())
    # Policy sensitivity is computed on one shared sample of instances (see `score
    # --sample`); fall back to the full-run findings when no sample run exists.
    sens_dir = work / "sensitivity" if (work / "sensitivity").is_dir() else work
    sensitivity = []
    for name in POLICIES:
        path = sens_dir / f"findings-{name}.json"
        if path.exists():
            f = json.loads(path.read_text())
            sensitivity.append(
                {
                    "policy": name,
                    "mrr": f["headline"]["mrr"],
                    "ready_given_resolved": f["headline"]["ready_given_resolved"],
                    "kendall_tau": f["headline"]["kendall_tau"],
                    "n_instances": f["study"]["n_instances"],
                }
            )
    scores = pd.read_parquet(work / f"scores-{policy}.parquet")
    rows: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for line in (work / f"gate-findings-{policy}.jsonl").read_text().splitlines():
        item = json.loads(line)
        rows[(item["submission"], item["instance_id"])] = item["findings"]
    instances = {
        i["instance_id"]: i
        for i in map(json.loads, (work / "instances.jsonl").read_text().splitlines())
    }
    ids = set(instances)
    patches = {(p.submission, p.instance_id): p.patch for p in corpus.load_predictions(raw, ids)}
    names = a.display_names(corpus.load_submissions(raw))
    e.export(
        findings,
        sensitivity,
        a.key_findings(findings),
        scores,
        rows,
        instances,
        patches,
        names,
        repos,
        out,
    )
    typer.echo(f"site data written to {out}")
