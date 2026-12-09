"""Statistics for the study: rates with paired bootstrap CIs, rank agreement, trends.

Input is the long ``scores`` table, one row per (submission, instance), with at least
``submission``, ``instance_id``, ``resolved`` (bool), ``verdict`` and one
``g_<gate>`` column per gate holding ``pass/warn/fail/skip``.

All resampling is over *instances*, and the same resample indices are used for every
submission, so differences between submissions are paired the way the benchmark is.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats as sps

N_BOOT = 10_000
SEED = 20261208


@dataclass(frozen=True)
class Matrices:
    """Submission × instance boolean matrices, rows sorted by submission id."""

    submissions: list[str]
    instances: list[str]
    resolved: np.ndarray  # (S, I) bool
    ready: np.ndarray  # (S, I) bool
    blocked: np.ndarray  # (S, I) bool


def matrices(scores: pd.DataFrame) -> Matrices:
    piv = scores.pivot(index="submission", columns="instance_id")
    subs = list(piv.index)
    insts = list(piv["resolved"].columns)
    verdict = piv["verdict"].to_numpy()
    return Matrices(
        submissions=subs,
        instances=insts,
        resolved=piv["resolved"].to_numpy(dtype=bool),
        ready=verdict == "ready",
        blocked=verdict == "block",
    )


def boot_indices(n_instances: int, n_boot: int = N_BOOT, seed: int = SEED) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.integers(0, n_instances, size=(n_boot, n_instances))


def rate_ci(x: np.ndarray, idx: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Point rate and 95 % percentile CI per row of a (S, I) boolean matrix."""
    point = x.mean(axis=1)
    boots = np.stack([x[:, b].mean(axis=1) for b in idx], axis=0)  # (B, S)
    lo, hi = np.percentile(boots, [2.5, 97.5], axis=0)
    return point, lo, hi


def conditional_rate_ci(
    num: np.ndarray, den: np.ndarray, idx: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """P(num | den) per row, with bootstrap CI. ``num`` must imply ``den``."""
    with np.errstate(invalid="ignore", divide="ignore"):
        point = num.sum(axis=1) / den.sum(axis=1)
        boots = np.stack(
            [num[:, b].sum(axis=1) / np.maximum(den[:, b].sum(axis=1), 1) for b in idx], axis=0
        )
    lo, hi = np.nanpercentile(boots, [2.5, 97.5], axis=0)
    return point, lo, hi


def ranks(values: np.ndarray) -> np.ndarray:
    """Competition ranks, 1 = best (highest value)."""
    return sps.rankdata(-values, method="min").astype(int)


def kendall_ci(a: np.ndarray, b: np.ndarray, idx: np.ndarray) -> dict[str, float]:
    """Kendall τ_b between per-submission rates of two (S, I) matrices, with bootstrap CI."""
    tau = float(sps.kendalltau(a.mean(axis=1), b.mean(axis=1)).statistic)
    boots = np.array(
        [sps.kendalltau(a[:, i].mean(axis=1), b[:, i].mean(axis=1)).statistic for i in idx[:2000]]
    )
    lo, hi = np.nanpercentile(boots, [2.5, 97.5])
    return {"tau": tau, "lo": float(lo), "hi": float(hi)}


def paired_wilcoxon(x: pd.Series, y: pd.Series) -> dict[str, float]:
    """Wilcoxon signed-rank on paired samples with the matched-pairs effect size r."""
    d = (x - y).dropna()
    d = d[d != 0]
    if len(d) < 10:
        return {
            "n": float(len(d)),
            "p": float("nan"),
            "r": float("nan"),
            "median_diff": float("nan"),
        }
    res = sps.wilcoxon(d)
    n = len(d)
    mean_w = n * (n + 1) / 4
    sd_w = np.sqrt(n * (n + 1) * (2 * n + 1) / 24)
    z = (res.statistic - mean_w) / sd_w
    return {
        "n": float(n),
        "p": float(res.pvalue),
        "r": float(abs(z) / np.sqrt(n)),
        "median_diff": float(np.median(d)),
    }


def trend_glm(df: pd.DataFrame) -> dict[str, float]:
    """Logistic regression of ready ~ years since first submission + kind + repo.

    Fitted on resolved patches only, with standard errors clustered by instance
    (the same task appears once per submission).
    """
    import statsmodels.formula.api as smf

    data = df[df["resolved"]].copy()
    data["ready_i"] = (data["verdict"] == "ready").astype(int)
    t0 = pd.to_datetime(data["date"]).min()
    data["years"] = (pd.to_datetime(data["date"]) - t0).dt.days / 365.25
    groups = pd.factorize(data["instance_id"])[0]
    model = smf.glm("ready_i ~ years + C(kind) + C(repo)", data=data, family=_binomial())
    fit = model.fit(cov_type="cluster", cov_kwds={"groups": groups})
    coef, se = float(fit.params["years"]), float(fit.bse["years"])
    extra: dict[str, object] = {}
    rag = "C(kind)[T.rag]"
    if rag in fit.params:
        # odds of "ready" for agent scaffolds relative to RAG baselines
        b, s = -float(fit.params[rag]), float(fit.bse[rag])
        extra["agent_vs_rag"] = {
            "value": float(np.exp(b)),
            "ci": [float(np.exp(b - 1.96 * s)), float(np.exp(b + 1.96 * s))],
        }
    return {
        **extra,
        "odds_ratio_per_year": float(np.exp(coef)),
        "or_lo": float(np.exp(coef - 1.96 * se)),
        "or_hi": float(np.exp(coef + 1.96 * se)),
        "p": float(fit.pvalues["years"]),
        "n": float(fit.nobs),
    }


def _binomial():  # type: ignore[no-untyped-def]
    import statsmodels.api as sm

    return sm.families.Binomial()
