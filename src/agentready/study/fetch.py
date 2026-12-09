"""Recreate ``data/raw`` from public sources.

SWE-bench/experiments moved submission logs and predictions to S3 in 2025, but the
``all_preds.jsonl`` files committed before the move are still in the repository's
git history. We recover each one from the parent of the commit that deleted it, so
the corpus is pinned to immutable git objects rather than to a mutable bucket.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

EXPERIMENTS_URL = "https://github.com/SWE-bench/experiments.git"
REPOS = (
    "astropy/astropy",
    "django/django",
    "matplotlib/matplotlib",
    "mwaskom/seaborn",
    "pallets/flask",
    "psf/requests",
    "pydata/xarray",
    "pylint-dev/pylint",
    "pytest-dev/pytest",
    "scikit-learn/scikit-learn",
    "sphinx-doc/sphinx",
    "sympy/sympy",
)
# Any current SWE-bench Verified submission lists all 500 instance ids.
VERIFIED_IDS_SOURCE = (
    "evaluation/verified/20260217_mini-v2.0.0_claude-4-6-opus/per_instance_details.json"
)


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, check=False)


def clone_experiments(dest: Path) -> Path:
    """Blob-less clone: trees and commits only; blobs are fetched on demand."""
    if not (dest / ".git").exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "git",
                "clone",
                "--quiet",
                "--filter=blob:none",
                "--no-checkout",
                EXPERIMENTS_URL,
                str(dest),
            ],
            check=True,
        )
    return dest


def deleted_predictions(experiments: Path) -> list[tuple[str, str]]:
    """(deleting commit, path) for every Verified ``all_preds.jsonl`` ever removed."""
    out = _git(
        experiments,
        "log",
        "--diff-filter=D",
        "--format=C %H",
        "--name-only",
        "--",
        "evaluation/verified/*/all_preds.jsonl",
    ).stdout.decode()
    found, commit = [], ""
    for line in out.splitlines():
        if line.startswith("C "):
            commit = line[2:]
        elif line.endswith("all_preds.jsonl"):
            found.append((commit, line))
    return found


def recover(experiments: Path, raw: Path) -> int:
    for sub in ("preds", "results", "meta"):
        (raw / sub).mkdir(parents=True, exist_ok=True)
    found = deleted_predictions(experiments)
    for commit, path in found:
        sub = path.split("/")[2]
        folder = f"evaluation/verified/{sub}"
        (raw / "preds" / f"{sub}.jsonl").write_bytes(
            _git(experiments, "show", f"{commit}^:{path}").stdout
        )
        for name, dest in (
            ("results/results.json", raw / "results" / f"{sub}.json"),
            ("metadata.yaml", raw / "meta" / f"{sub}.yaml"),
        ):
            blob = _git(experiments, "show", f"HEAD:{folder}/{name}")
            if blob.returncode != 0:
                blob = _git(experiments, "show", f"{commit}^:{folder}/{name}")
            dest.write_bytes(blob.stdout)
    ids = json.loads(_git(experiments, "show", f"HEAD:{VERIFIED_IDS_SOURCE}").stdout)
    (raw / "verified_ids.txt").write_text("\n".join(sorted(ids)) + "\n")
    return len(found)


def clone_repos(root: Path) -> None:
    """Bare, full clones: pre-image blobs are looked up by abbreviated hash."""
    root.mkdir(parents=True, exist_ok=True)
    for repo in REPOS:
        dest = root / f"{repo.replace('/', '_')}.git"
        if not dest.exists():
            subprocess.run(
                ["git", "clone", "--quiet", "--bare", f"https://github.com/{repo}.git", str(dest)],
                check=True,
            )
