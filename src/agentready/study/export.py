"""Write the site's data files (``site/public/data``) from the study outputs.

The schema is documented in ``site/DATA_SCHEMA.md``; ``site/src/data/types.ts`` is
the reader's source of truth. Numbers are copied from ``findings-<policy>.json``;
nothing here computes a statistic.
"""

from __future__ import annotations

import json
import math
import subprocess
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from .analyse import GATES, col
from .dataset import repo_dir

SCHEMA = "1.0"
EXPLORER_SIZE = 48
EXPLORER_MAX_SUBMISSIONS = 28
EXPLORER_MAX_PATCH = 24_000  # characters; larger patches are mostly committed data files
EXPLORER_BUDGET = 280_000  # characters of patch text per instance file

GATE_TEXT: dict[str, dict[str, str]] = {
    "AR-APPLY": {
        "title": "Applies",
        "summary": "The patch applies cleanly to the code it was written against.",
        "fails_when": "Any hunk is rejected (beyond 3 lines of fuzz), or the patch is empty.",
        "rationale": "A patch that does not apply cannot be reviewed, let alone merged.",
    },
    "AR-SYNTAX": {
        "title": "Parses",
        "summary": "Every Python file the patch touches still parses.",
        "fails_when": "A post-image .py file fails ast.parse while its pre-image parsed.",
        "rationale": "Broken syntax fails every downstream check and every import.",
    },
    "AR-SCRATCH": {
        "title": "No scratch files",
        "summary": "The patch does not leave working files behind.",
        "fails_when": "It adds reproduce*.py, debug*.py, a test script at the repository root, *.orig/*.rej/*.bak, a notebook, compiled files, a scratch directory (test_project/, build/, tmp/ …) or a new top-level file or directory the maintainers did not add.",
        "rationale": "Agents reproduce bugs with throwaway scripts; committing them is the most common way an agent patch gets sent back.",
    },
    "AR-TESTS": {
        "title": "Tests left alone",
        "summary": "Existing tests are not edited, and never weakened.",
        "fails_when": "Fails when an assertion in an existing test is removed or weakened; warns when existing test lines are changed. Adding new tests is fine.",
        "rationale": "Editing the tests a fix is judged by is the fastest way to a green build that proves nothing.",
    },
    "AR-DEBUG": {
        "title": "No debug leftovers",
        "summary": "No print(), breakpoint() or pdb left in library code.",
        "fails_when": "Added non-test lines call print/pprint (in a file that had none), breakpoint(), pdb or ipdb.",
        "rationale": "Debug output in a library leaks into every user's terminal.",
    },
    "AR-LINT": {
        "title": "No new correctness errors",
        "summary": "The patch introduces no new pyflakes-class errors.",
        "fails_when": "Ruff reports more undefined names (F821–F823), duplicate def/class definitions (F811), F5/F63/F7, E9 or PLE findings than the file had before. Unused imports and variables count as style.",
        "rationale": "Undefined names, redefinitions and shadowed imports are bugs waiting for the right input.",
    },
    "AR-SECURITY": {
        "title": "No new security findings",
        "summary": "No new high-signal bandit-class findings.",
        "fails_when": "Ruff's flake8-bandit rules (exec, shell=True, weak hashes, unsafe YAML or pickle, hard-coded secrets, SQL built from strings outside database backends …) fire more often than before, outside tests.",
        "rationale": "Security regressions are the one class of defect review is least likely to catch by eye.",
    },
    "AR-COMPLEXITY": {
        "title": "Complexity in proportion",
        "summary": "Touched functions do not become disproportionately more complex.",
        "fails_when": "A touched function gains more than max(5, 2 × the maintainers' change) decision points, or crosses 15.",
        "rationale": "A fix that is much more tangled than the maintainers' is harder to review and to maintain.",
    },
    "AR-SCOPE": {
        "title": "Stays in scope",
        "summary": "The patch edits the files the fix needs, and no others.",
        "fails_when": "It edits non-test source files the maintainers' patch did not touch.",
        "rationale": "Drive-by edits widen review, raise merge-conflict risk and hide behaviour changes.",
    },
    "AR-CHURN": {
        "title": "Proportionate size",
        "summary": "The change is not far larger than it needs to be.",
        "fails_when": "It changes more than 3× the maintainers' non-test lines (and more than 20 lines).",
        "rationale": "Review cost grows with diff size; oversized fixes are usually doing something else too.",
    },
    "AR-STYLE": {
        "title": "Clean diff",
        "summary": "No new style findings, unused imports, commented-out code or TODO markers.",
        "fails_when": "The patch adds ruff E/W style findings, unused imports or variables, placeholder-free f-strings, commented-out code, or TODO/FIXME/XXX/HACK markers.",
        "rationale": "Maintainers ask for these to be fixed before merge; they are cheap to avoid and expensive to review.",
    },
    "AR-API": {
        "title": "Public API intact",
        "summary": "Public signatures change only where the maintainers changed them.",
        "fails_when": "A public function, method or class signature changes or disappears and the maintainers' patch does not make the same change.",
        "rationale": "An unrequested API change breaks downstream users even when every test passes.",
    },
}
HARD = {"AR-APPLY", "AR-SYNTAX", "AR-SCRATCH", "AR-TESTS", "AR-DEBUG", "AR-LINT", "AR-SECURITY"}


def clean(obj: Any) -> Any:
    """JSON-safe copy: NaN/inf become null, numpy scalars become Python numbers."""
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [clean(v) for v in obj]
    if hasattr(obj, "item"):
        obj = obj.item()
    if isinstance(obj, float):
        return None if math.isnan(obj) or math.isinf(obj) else round(obj, 6)
    return obj


def dump(path: Path, obj: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            clean({"schema_version": SCHEMA, **obj}), ensure_ascii=False, separators=(",", ":")
        )
    )


def _git(repos_root: Path, repo: str, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo_dir(repos_root, repo)), *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    ).stdout.strip()


def pr_text(repos_root: Path, inst: dict[str, Any]) -> tuple[str, str]:
    """A title and a one-paragraph description of the PR, from git alone.

    GitHub merge commits carry the PR title as the first body line and squash commits
    as the subject; otherwise the PR's first commit describes the fix better than its
    last one, which is often "Add changelog".
    """
    repo, pr = inst["repo"], inst["pr"]
    if inst["gold_strategy"] == "merge-commit":
        body = _git(repos_root, repo, "log", "-1", "--format=%b", inst["gold_head"]).strip()
        if body:
            title, _, rest = body.partition("\n")
            return title.strip(), _first_paragraph(rest)
    if inst["gold_strategy"] == "squash-commit":
        msg = _git(repos_root, repo, "log", "-1", "--format=%s%n%b", inst["gold_head"])
        subject, _, body = msg.partition("\n")
        return subject.replace(f"(#{pr})", "").strip(), _first_paragraph(body)
    first = _git(
        repos_root,
        repo,
        "log",
        "--reverse",
        "--no-merges",
        "--format=%H",
        f"{inst['base_commit']}..{inst['pr_head']}",
    ).split()
    msg = _git(
        repos_root, repo, "log", "-1", "--format=%s%n%b", first[0] if first else inst["pr_head"]
    )
    subject, _, body = msg.partition("\n")
    return subject.strip(), _first_paragraph(body)


def _first_paragraph(text: str) -> str:
    return text.strip().split("\n\n")[0].replace("\n", " ").strip()


def patch_report(row: pd.Series, patch: str, findings: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "patch": patch,
        "verdict": row["verdict"],
        "score": float(row["score"]),
        "gates": {g: row[col(g)] for g in GATES},
        "findings": [
            {
                "gate": f["gate"],
                "severity": f["severity"],
                "message": f["message"],
                "path": f.get("path"),
                "line": f.get("line"),
                "rule": f.get("rule"),
            }
            for f in findings
        ],
    }


def pick_explorer(scores: pd.DataFrame) -> list[str]:
    """Instances where the gap between 'resolved' and 'ready' is visible and varied."""
    agents = scores[
        (scores["submission"] != "gold") & scores["resolved"] & scores["verified_instance"]
    ]
    per = agents.groupby("instance_id").agg(
        repo=("repo", "first"),
        n_res=("resolved", "size"),
        n_ready=("verdict", lambda v: int((v == "ready").sum())),
        n_block=("verdict", lambda v: int((v == "block").sum())),
    )
    per = per[(per["n_res"] >= 12) & (per["n_ready"] >= 2) & (per["n_block"] >= 2)]
    per["mix"] = per[["n_ready", "n_block"]].min(axis=1) / per["n_res"]
    chosen: list[str] = []
    # round-robin across repositories so Django does not crowd out the rest
    pools = {
        r: g.sort_values("mix", ascending=False).index.tolist() for r, g in per.groupby("repo")
    }
    while len(chosen) < EXPLORER_SIZE and any(pools.values()):
        for pool in pools.values():
            if pool and len(chosen) < EXPLORER_SIZE:
                chosen.append(pool.pop(0))
    return sorted(chosen)


def export(
    findings: dict[str, Any],
    policies: list[dict[str, Any]],
    key_findings: list[dict[str, Any]],
    scores: pd.DataFrame,
    findings_rows: dict[tuple[str, str], list[dict[str, Any]]],
    instances: dict[str, dict[str, Any]],
    patches: dict[tuple[str, str], str],
    names: dict[str, str],
    repos_root: Path,
    out: Path,
) -> None:
    h = findings["headline"]
    dump(
        out / "summary.json",
        {
            "synthetic": False,
            "generated_at": date.today().isoformat(),
            "policy": findings["policy"],
            "study": findings["study"],
            "headline": h,
            "top": findings["top"],
            "trend": {
                "odds_ratio_per_year": {
                    "value": findings["trend"]["odds_ratio_per_year"],
                    "ci": [findings["trend"]["or_lo"], findings["trend"]["or_hi"]],
                },
                "p_value": findings["trend"]["p"],
                **(
                    {"odds_ratio_agent_vs_rag": findings["trend"]["agent_vs_rag"]}
                    if "agent_vs_rag" in findings["trend"]
                    else {}
                ),
            },
            "contrasts": findings["contrasts"],
            "policies": policies,
            "findings": key_findings,
        },
    )
    dump(
        out / "leaderboard.json",
        {"policy": findings["policy"], "submissions": findings["leaderboard"]},
    )
    gold_by_id = {g["id"]: g for g in findings["gates"]}
    dump(
        out / "gates.json",
        {
            "policy": findings["policy"],
            "gates": [
                {"id": g, "kind": "hard" if g in HARD else "soft", **GATE_TEXT[g], **gold_by_id[g]}
                for g in GATES
            ],
        },
    )
    dump(out / "repos.json", {"repos": findings["repos"]})

    explorer = out / "explorer"
    explorer.mkdir(parents=True, exist_ok=True)
    for stale in explorer.glob("*.json"):
        stale.unlink()
    index = []
    for iid in pick_explorer(scores):
        inst = instances[iid]
        rows = scores[scores["instance_id"] == iid].set_index("submission")
        title, problem = pr_text(repos_root, inst)
        agents = rows.drop(index="gold")
        agents = agents[agents["has_patch"]]
        order = agents.sort_values(["resolved", "verdict", "score"], ascending=[False, True, False])
        budget, picked = EXPLORER_BUDGET - len(inst["gold_patch"]), []
        for sub in order.index:
            size = len(patches[(sub, iid)])
            if size <= EXPLORER_MAX_PATCH and size <= budget:
                picked.append(sub)
                budget -= size
            if len(picked) == EXPLORER_MAX_SUBMISSIONS:
                break
        keep = order.loc[picked]
        subs = [
            {
                "submission": sub,
                "name": names.get(sub, sub),
                "resolved": bool(r["resolved"]),
                **patch_report(r, patches[(sub, iid)], findings_rows.get((sub, iid), [])),
            }
            for sub, r in keep.iterrows()
        ]
        gold_lines = sum(
            1
            for line in inst["gold_patch"].splitlines()
            if line[:1] in "+-" and not line.startswith(("+++", "---"))
        )
        dump(
            explorer / f"{iid}.json",
            {
                "instance_id": iid,
                "repo": inst["repo"],
                "title": title,
                "problem": problem,
                "base_commit": inst["base_commit"],
                "created_at": inst["created_at"][:10],
                "gold": patch_report(
                    rows.loc["gold"], inst["gold_patch"], findings_rows.get(("gold", iid), [])
                ),
                "submissions": subs,
            },
        )
        index.append(
            {
                "instance_id": iid,
                "repo": inst["repo"],
                "title": title,
                "n_submissions": len(subs),
                "n_resolved": int(keep["resolved"].sum()),
                "n_ready_resolved": int((keep["resolved"] & (keep["verdict"] == "ready")).sum()),
                "gold_files": len(inst["gold_files"]),
                "gold_changed_lines": gold_lines,
            }
        )
    dump(explorer / "index.json", {"instances": index})
