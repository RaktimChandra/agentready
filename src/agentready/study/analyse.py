"""Turn the scores table into every number the write-up and the site quote.

The output, ``findings-<policy>.json``, is the single source of truth: the site's
copy and the README read numbers from it, never from hand-typed constants.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import corpus, stats

GATES = [
    "AR-APPLY", "AR-SYNTAX", "AR-SCRATCH", "AR-TESTS", "AR-DEBUG", "AR-LINT",
    "AR-SECURITY", "AR-COMPLEXITY", "AR-SCOPE", "AR-CHURN", "AR-STYLE", "AR-API",
]  # fmt: skip


def col(gate: str) -> str:
    return "g_" + gate.removeprefix("AR-").lower()


def gate_failed(df: pd.DataFrame, gate: str) -> pd.Series:
    """A gate 'fails' for reporting purposes when it stops a ready verdict."""
    return df[col(gate)].isin(["warn", "fail"])


def estimate(point: float, lo: float, hi: float) -> dict[str, Any]:
    return {"value": round(float(point), 6), "ci": [round(float(lo), 6), round(float(hi), 6)]}


def pooled_ci(flags: np.ndarray, idx: np.ndarray, mask: np.ndarray | None = None) -> dict[str, Any]:
    """Pooled rate over all cells of an (S, I) matrix, resampling instances."""
    if mask is None:
        point = flags.mean()
        boots = [flags[:, b].mean() for b in idx[:2000]]
    else:
        point = flags[mask].mean()
        boots = [flags[:, b][mask[:, b]].mean() if mask[:, b].any() else np.nan for b in idx[:2000]]
    lo, hi = np.nanpercentile(boots, [2.5, 97.5])
    return estimate(point, lo, hi)


def analyse(scores: pd.DataFrame, subs: list[corpus.Submission], policy: str) -> dict[str, Any]:
    meta = {s.id: s for s in subs}
    agents = scores[scores["submission"] != "gold"].copy()
    gold = scores[scores["submission"] == "gold"].set_index("instance_id")
    agents["date"] = agents["submission"].map(lambda s: meta[s].date)
    agents["kind"] = agents["submission"].map(lambda s: meta[s].kind)

    m = stats.matrices(agents)
    idx = stats.boot_indices(len(m.instances))
    ready_res = m.resolved & m.ready

    res, res_lo, res_hi = stats.rate_ci(m.resolved, idx)
    mrr, mrr_lo, mrr_hi = stats.rate_ci(ready_res, idx)
    rgr, rgr_lo, rgr_hi = stats.conditional_rate_ci(ready_res, m.resolved, idx)
    r_res, r_mrr = stats.ranks(res), stats.ranks(mrr)

    resolved_rows = agents[agents["resolved"]]
    names = display_names(subs)
    board = []
    for i, sub in enumerate(m.submissions):
        rows = resolved_rows[resolved_rows["submission"] == sub]
        s = meta[sub]
        verdicts = rows["verdict"].value_counts(normalize=True)
        board.append(
            {
                "id": sub,
                "name": names[sub],
                "org": s.org,
                "date": s.date,
                "kind": s.kind,
                "open_weights": s.open_weights,
                "n_instances": len(m.instances),
                "n_resolved": int(m.resolved[i].sum()),
                "n_ready_resolved": int(ready_res[i].sum()),
                "resolved": float(res[i]),
                "resolved_ci": [float(res_lo[i]), float(res_hi[i])],
                "mrr": float(mrr[i]),
                "mrr_ci": [float(mrr_lo[i]), float(mrr_hi[i])],
                "ready_given_resolved": float(np.nan_to_num(rgr[i])),
                "ready_given_resolved_ci": [
                    float(np.nan_to_num(rgr_lo[i])),
                    float(np.nan_to_num(rgr_hi[i])),
                ],
                "rank_resolved": int(r_res[i]),
                "rank_mrr": int(r_mrr[i]),
                "verdicts_resolved": {
                    v: float(verdicts.get(v, 0.0)) for v in ("ready", "review", "block")
                },
                "gate_fail_rates": {
                    g: float(gate_failed(rows, g).mean()) if len(rows) else 0.0 for g in GATES
                },
                "median_score": float(rows["score"].median()) if len(rows) else 0.0,
            }
        )

    tau = stats.kendall_ci(m.resolved, ready_res, idx)
    shifts = np.abs(r_res - r_mrr)
    rise = int(np.argmax(r_res - r_mrr))
    fall = int(np.argmax(r_mrr - r_res))

    gate_rows = []
    for g in GATES:
        gf = gate_failed(gold, g).to_numpy()
        boots = [gf[b].mean() for b in idx[:2000]]
        lo, hi = np.percentile(boots, [2.5, 97.5])
        gate_rows.append(
            {
                "id": g,
                "gold_fail_rate": float(gf.mean()),
                "gold_fail_ci": [float(lo), float(hi)],
                "gold_n": len(gf),
                "agent_fail_rate": float(gate_failed(resolved_rows, g).mean()),
            }
        )

    gold_ready = (gold["verdict"] == "ready").to_numpy()
    gb = [gold_ready[b].mean() for b in idx[:2000]]

    # Paired agent-vs-gold contrasts on resolved patches, one agent value per instance
    # (the median across submissions that resolved it) so instances weigh equally.
    contrasts = []
    for metric, column, label in (
        ("churn", "s_churn", "Changed non-test lines"),
        ("cc_delta", "m_complexity_cc_delta_sum", "Cyclomatic-complexity change"),
    ):
        if column not in agents.columns:
            continue
        a = resolved_rows.groupby("instance_id")[column].median()
        g = gold[column].reindex(a.index)
        w = stats.paired_wilcoxon(a, g)
        contrasts.append(
            {
                "metric": metric,
                "label": label,
                "agent_median": float(a.median()),
                "gold_median": float(g.median()),
                "p_value": w["p"],
                "effect_r": w["r"],
                "n": int(w["n"]),
            }
        )

    trend = stats.trend_glm(agents)
    by_repo = []
    for repo, rows in agents.groupby("repo"):
        rr = rows[rows["resolved"]]
        gold_r = gold[gold["repo"] == repo]
        by_repo.append(
            {
                "repo": repo,
                "n_instances": int(rows["instance_id"].nunique()),
                "n_patches": len(rows),
                "resolved": float(rows["resolved"].mean()),
                "mrr": float((rows["resolved"] & (rows["verdict"] == "ready")).mean()),
                "ready_given_resolved": float((rr["verdict"] == "ready").mean())
                if len(rr)
                else 0.0,
                "ready_given_resolved_ci": _instance_ci(rr),
                "gold_ready_rate": float((gold_r["verdict"] == "ready").mean()),
                "gate_fail_rates": {
                    g: float(gate_failed(rr, g).mean()) if len(rr) else 0.0 for g in GATES
                },
            }
        )

    verified_mask = agents.groupby("instance_id")["verified_instance"].first()
    verified_ids = set(verified_mask[verified_mask].index)
    rv = resolved_rows[resolved_rows["instance_id"].isin(verified_ids)]

    return {
        "policy": policy,
        "study": {
            "n_submissions": len(m.submissions),
            "n_instances": len(m.instances),
            "n_patches": len(agents),
            "n_patches_nonempty": int(agents["has_patch"].sum()),
            "n_resolved_patches": len(resolved_rows),
            "n_repos": int(agents["repo"].nunique()),
            "date_first": min(s.date for s in subs),
            "date_last": max(s.date for s in subs),
            "bootstrap_resamples": int(idx.shape[0]),
            "ci_level": 0.95,
            "gold_threshold": 0.05,
            "n_verified_instances": len(verified_ids),
            "median_ms_per_patch": float(agents["ms"].median()),
        },
        "headline": {
            "resolved_rate": pooled_ci(m.resolved, idx),
            "mrr": pooled_ci(ready_res, idx),
            "ready_given_resolved": pooled_ci(ready_res, idx, mask=m.resolved),
            "ready_given_resolved_verified_only": float((rv["verdict"] == "ready").mean()),
            # Same scoring as gold (absolute thresholds, no reference): the like-for-like
            # comparison with gold_ready_rate.
            "ready_given_resolved_abs": float((resolved_rows["verdict_abs"] == "ready").mean()),
            "block_given_resolved": float((resolved_rows["verdict"] == "block").mean()),
            "not_blocked_given_resolved": float((resolved_rows["verdict"] != "block").mean()),
            # Counterfactual: the same patches with their scratch files stripped. Other
            # gates already ignore scratch files, so this is "every other gate passes".
            "ready_given_resolved_excl_scratch": float(
                (
                    ~resolved_rows[[col(g) for g in GATES if g != "AR-SCRATCH"]].isin(
                        ["warn", "fail"]
                    )
                )
                .all(axis=1)
                .mean()
            ),
            "review_given_resolved": float((resolved_rows["verdict"] == "review").mean()),
            "gold_ready_rate": estimate(gold_ready.mean(), *np.percentile(gb, [2.5, 97.5])),
            "kendall_tau": estimate(tau["tau"], tau["lo"], tau["hi"]),
            "n_rank_changes": int((shifts > 0).sum()),
            "median_abs_rank_shift": float(np.median(shifts)),
            "max_abs_rank_shift": int(shifts.max()),
        },
        "top": {
            "by_resolved": _who(board, int(np.argmin(r_res)), "resolved"),
            "by_mrr": _who(board, int(np.argmin(r_mrr)), "mrr"),
            "largest_rise": _mover(board, rise),
            "largest_fall": _mover(board, fall),
        },
        "trend": trend,
        "by_period": _by_period(resolved_rows),
        "contrasts": contrasts,
        "leaderboard": board,
        "gates": gate_rows,
        "repos": by_repo,
    }


def display_names(subs: list[corpus.Submission]) -> dict[str, str]:
    """Leaderboard names, disambiguated by submission date where two share a name."""
    by_name: dict[str, list[corpus.Submission]] = {}
    for s in subs:
        by_name.setdefault(s.name, []).append(s)
    names: dict[str, str] = {}
    for name, group in by_name.items():
        if len(group) == 1:
            names[group[0].id] = name
            continue
        months = {s.date[:7] for s in group}
        for k, s in enumerate(sorted(group, key=lambda g: g.id), 1):
            if len(months) == len(group):
                tag = s.date[:7]
            elif len({g.date for g in group}) == len(group):
                tag = s.date
            else:
                tag = f"run {k}"
            names[s.id] = f"{name} ({tag})"
    return names


def _instance_ci(resolved: pd.DataFrame, n_boot: int = 2000) -> list[float]:
    """95 % CI of P(ready | resolved), resampling the instances these rows belong to."""
    if resolved.empty:
        return [0.0, 0.0]
    per = resolved.groupby("instance_id")["verdict"].agg(
        ready=lambda v: int((v == "ready").sum()), n="size"
    )
    ready, n = per["ready"].to_numpy(), per["n"].to_numpy()
    idx = np.random.default_rng(stats.SEED).integers(0, len(per), size=(n_boot, len(per)))
    boots = ready[idx].sum(axis=1) / n[idx].sum(axis=1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return [float(lo), float(hi)]


def _by_period(resolved: pd.DataFrame) -> list[dict[str, Any]]:
    """Readiness and scratch prevalence of resolved patches by half-year of submission."""
    d = pd.to_datetime(resolved["date"])
    period = d.dt.year.astype(str) + "H" + ((d.dt.month > 6).astype(int) + 1).astype(str)
    out = []
    for name, rows in resolved.groupby(period):
        out.append(
            {
                "period": name,
                "n_submissions": int(rows["submission"].nunique()),
                "n_resolved": len(rows),
                "ready_given_resolved": float((rows["verdict"] == "ready").mean()),
                "scratch_rate": float(gate_failed(rows, "AR-SCRATCH").mean()),
            }
        )
    return out


def _who(board: list[dict[str, Any]], i: int, key: str) -> dict[str, Any]:
    return {"id": board[i]["id"], "name": board[i]["name"], "value": board[i][key]}


def _mover(board: list[dict[str, Any]], i: int) -> dict[str, Any]:
    b = board[i]
    return {
        "id": b["id"],
        "name": b["name"],
        "rank_resolved": b["rank_resolved"],
        "rank_mrr": b["rank_mrr"],
    }


def write(findings: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(findings, indent=1, default=float))


def key_findings(f: dict[str, Any]) -> list[dict[str, Any]]:
    """The Overview's findings, as templates plus the numbers they quote."""
    h, s, top = f["headline"], f["study"], f["top"]
    periods = [p for p in f["by_period"] if p["n_resolved"] >= 500]
    early, late = periods[0], periods[-1]
    rise = top["largest_rise"]
    return [
        {
            "id": "resolved-not-ready",
            "headline": "Only {rgr} of patches that pass the hidden tests would clear review untouched.",
            "detail": "Across {n} resolved patches from {subs} submissions, {block} would be blocked outright and {review} sent back for review.",
            "values": {
                "rgr": {"format": "percent", **h["ready_given_resolved"]},
                "n": {"format": "integer", "value": s["n_resolved_patches"]},
                "subs": {"format": "integer", "value": s["n_submissions"]},
                "block": {"format": "percent", "value": h["block_given_resolved"]},
                "review": {"format": "percent", "value": h["review_given_resolved"]},
            },
        },
        {
            "id": "gold-calibration",
            "headline": "The maintainers' own patches clear the same gates {gold} of the time.",
            "detail": "Scored the same way, without a reference patch, resolved agent patches clear them {abs} of the time: a gap of {gap} between passing the tests and being mergeable.",
            "values": {
                "gold": {"format": "percent", **h["gold_ready_rate"]},
                "abs": {"format": "percent", "value": h["ready_given_resolved_abs"]},
                "gap": {
                    "format": "pp",
                    "value": h["gold_ready_rate"]["value"] - h["ready_given_resolved_abs"],
                },
            },
        },
        {
            "id": "scratch-trend",
            "headline": "Newer agents leave more behind: readiness of resolved patches fell from {early} to {late}.",
            "detail": "Between {p0} and {p1} the share of resolved patches that commit a reproduction or scratch script rose from {s0} to {s1}. Strip those files and {cf} of resolved patches would clear every other gate.",
            "values": {
                "early": {"format": "percent", "value": early["ready_given_resolved"]},
                "late": {"format": "percent", "value": late["ready_given_resolved"]},
                "p0": {"format": "text", "value": early["period"].replace("H", " H")},
                "p1": {"format": "text", "value": late["period"].replace("H", " H")},
                "s0": {"format": "percent", "value": early["scratch_rate"]},
                "s1": {"format": "percent", "value": late["scratch_rate"]},
                "cf": {"format": "percent", "value": h["ready_given_resolved_excl_scratch"]},
            },
        },
        {
            "id": "rankings-disagree",
            "headline": "Ranked by merge-readiness, {moved} of {subs} submissions change place.",
            "detail": "Kendall's τ between the two rankings is {tau}. {name} moves from #{from} to #{to}.",
            "values": {
                "moved": {"format": "integer", "value": h["n_rank_changes"]},
                "subs": {"format": "integer", "value": s["n_submissions"]},
                "tau": {"format": "tau", **h["kendall_tau"]},
                "name": {"format": "text", "value": rise["name"]},
                "from": {"format": "integer", "value": rise["rank_resolved"]},
                "to": {"format": "integer", "value": rise["rank_mrr"]},
            },
        },
    ]
