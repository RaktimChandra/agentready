# Site data schema

The site is static. At runtime it fetches JSON from `public/data/` (served at
`<base>/data/`). The study pipeline (`agentready study export`) writes these files; until
it has run, `scripts/make-fixtures.mjs` writes synthetic stand-ins with the same shape.

The TypeScript source of truth is [`src/data/types.ts`](src/data/types.ts). This page is
the prose version for people writing the exporter.

## Conventions

| Thing                | Rule                                                                                       | Example          |
| -------------------- | ------------------------------------------------------------------------------------------ | ---------------- |
| Rates                | fractions in `[0, 1]`, never percentages                                                   | `0.412`          |
| Confidence intervals | `[lo, hi]`, same unit as the estimate, 95 % unless `summary.study.ci_level` says otherwise | `[0.388, 0.437]` |
| Dates                | ISO `YYYY-MM-DD`                                                                           | `"2024-06-20"`   |
| Ranks                | 1-based, 1 is best, ties share the lower rank                                              | `3`              |
| Gate ids             | one of the 12 ids in ARCHITECTURE.md §1.3                                                  | `"AR-SCOPE"`     |
| Gate "failure"       | the gate returned `warn` **or** `fail` (anything that stops a `ready` verdict)             |                  |
| `schema_version`     | string `"1.0"` on every top-level object                                                   |                  |

Every file is a single JSON object (no top-level arrays) so fields can be added later
without breaking readers. Unknown fields are ignored by the site.

## Files

```
public/data/
├── summary.json             headline numbers and key findings
├── leaderboard.json         one row per submission
├── gates.json               gate catalogue and gold calibration
├── repos.json               one row per repository
└── explorer/
    ├── index.json           list of instances in the explorer
    └── <instance_id>.json   one file per instance, loaded on demand
```

### `summary.json`

| Field                                                           | Type                                                            | Meaning                                                                                       |
| --------------------------------------------------------------- | --------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| `synthetic`                                                     | bool                                                            | `true` for fixture data. Shows the "preview data" ribbon. **Set to `false` in real exports.** |
| `generated_at`                                                  | date                                                            | Export date.                                                                                  |
| `policy`                                                        | `"lenient" \| "default" \| "strict"`                            | Policy behind every headline number.                                                          |
| `study.n_submissions` / `n_instances` / `n_patches` / `n_repos` | int                                                             | Size of the study.                                                                            |
| `study.date_first`, `study.date_last`                           | date                                                            | Release dates of the earliest and latest submission.                                          |
| `study.bootstrap_resamples`                                     | int                                                             | e.g. `10000`.                                                                                 |
| `study.ci_level`                                                | number                                                          | e.g. `0.95`.                                                                                  |
| `study.gold_threshold`                                          | rate                                                            | Gold failure rate above which a gate is flagged, e.g. `0.05`.                                 |
| `headline.resolved_rate`                                        | Estimate                                                        | Pooled share of patches that resolve the task.                                                |
| `headline.mrr`                                                  | Estimate                                                        | Pooled Merge-Ready Rate: P(resolved ∧ ready).                                                 |
| `headline.ready_given_resolved`                                 | Estimate                                                        | P(ready \| resolved).                                                                         |
| `headline.gold_ready_rate`                                      | Estimate                                                        | Share of gold patches the gates call ready.                                                   |
| `headline.kendall_tau`                                          | Estimate                                                        | Kendall τ-b between the two rankings.                                                         |
| `headline.n_rank_changes`                                       | int                                                             | Submissions whose rank moves.                                                                 |
| `headline.median_abs_rank_shift`                                | number                                                          | Median of \|rank_resolved − rank_mrr\|.                                                       |
| `top.by_resolved`, `top.by_mrr`                                 | `{id, name, value}`                                             | Leaders of each ranking.                                                                      |
| `top.largest_rise`, `top.largest_fall`                          | `{id, name, rank_resolved, rank_mrr}`                           | Biggest movers.                                                                               |
| `trend.odds_ratio_per_year`                                     | Estimate                                                        | GLM odds ratio of `ready` per year of release date (resolved patches).                        |
| `trend.p_value`                                                 | number                                                          | p-value for the release-date term.                                                            |
| `trend.odds_ratio_agent_vs_rag`                                 | Estimate                                                        | GLM odds ratio, agent scaffolds vs RAG baselines.                                             |
| `contrasts[]`                                                   | `{metric, label, agent_median, gold_median, p_value, effect_r}` | Paired agent-vs-gold contrasts (Wilcoxon). `metric` ∈ `churn`, `files_touched`, `cc_delta`.   |
| `policies[]`                                                    | `{policy, mrr, ready_given_resolved, kendall_tau}`              | Sensitivity of the headline to the policy choice.                                             |
| `findings[]`                                                    | KeyFinding                                                      | 3–4 key findings shown on the Overview, in order.                                             |

`Estimate` is `{ "value": number, "ci": [lo, hi] }`.

A **KeyFinding** carries its own numbers so the site never hard-codes them:

```json
{
  "id": "resolved-not-ready",
  "headline": "Only {rgr} of patches that pass the hidden tests would clear review untouched.",
  "detail": "Across {n} resolved patches, the most common reason is scope: {scope} touch files the maintainers left alone.",
  "values": {
    "rgr": { "value": 0.412, "format": "percent", "ci": [0.398, 0.426] },
    "n": { "value": 15020, "format": "integer" },
    "scope": { "value": 0.231, "format": "percent" }
  }
}
```

`{name}` in `headline`/`detail` is replaced by `values[name]`, formatted by `format`.
`value` is a number for every format except `text`, where it is a string (a submission
name, a repository, a gate id):

| `format`  | Input                   | Rendered                                                                                                                        |
| --------- | ----------------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| `percent` | fraction                | `41%` (one decimal below 10 %)                                                                                                  |
| `pp`      | difference of fractions | `12 points`                                                                                                                     |
| `integer` | count                   | `15,020`                                                                                                                        |
| `number`  | any                     | `1.7`                                                                                                                           |
| `ratio`   | multiplier              | `3.1×`                                                                                                                          |
| `tau`     | correlation             | `0.58`                                                                                                                          |
| `text`    | string                  | shown verbatim; a gate id (`"AR-SCRATCH"`) is shown as its title from `gates.json` (`No scratch files`), falling back to the id |

### `leaderboard.json`

`{ schema_version, policy, submissions: LeaderboardEntry[] }`. Order does not matter.

| Field                                             | Type                     | Meaning                                                                              |
| ------------------------------------------------- | ------------------------ | ------------------------------------------------------------------------------------ |
| `id`                                              | string                   | Folder name in `SWE-bench/experiments/evaluation/verified/`. Used in URLs.           |
| `name`, `org`                                     | string                   | Display name and organisation.                                                       |
| `date`                                            | date                     | Release date.                                                                        |
| `kind`                                            | `"rag" \| "agent"`       | RAG baseline or agent scaffold.                                                      |
| `open_weights`                                    | bool                     | Whether the underlying model has open weights.                                       |
| `n_instances`, `n_resolved`, `n_ready_resolved`   | int                      | Counts behind the rates.                                                             |
| `resolved`, `resolved_ci`                         | rate, CI                 | % resolved as the official leaderboard reports it.                                   |
| `mrr`, `mrr_ci`                                   | rate, CI                 | Merge-Ready Rate.                                                                    |
| `ready_given_resolved`, `ready_given_resolved_ci` | rate, CI                 | P(ready \| resolved).                                                                |
| `rank_resolved`, `rank_mrr`                       | int                      | Ranks within this file (1 = best).                                                   |
| `verdicts_resolved`                               | `{ready, review, block}` | Verdict mix among resolved patches; sums to 1.                                       |
| `gate_fail_rates`                                 | `{GateId: rate}`         | Share of **resolved** patches on which each gate warns or fails. All 12 ids present. |
| `median_score`                                    | number 0–100             | Median score of resolved patches.                                                    |

### `gates.json`

`{ schema_version, policy, gates: GateInfo[] }`, in display order.

| Field                                      | Type               | Meaning                                             |
| ------------------------------------------ | ------------------ | --------------------------------------------------- |
| `id`, `title`                              | string             | e.g. `"AR-SCOPE"`, `"Scope"`.                       |
| `kind`                                     | `"hard" \| "soft"` | Hard gates block; soft gates send to review.        |
| `summary`                                  | string             | One plain-language sentence.                        |
| `fails_when`                               | string             | Exact condition under the current policy.           |
| `rationale`                                | string             | Why a maintainer cares.                             |
| `gold_fail_rate`, `gold_fail_ci`, `gold_n` | rate, CI, int      | Failure rate on gold patches (false-positive rate). |
| `agent_fail_rate`                          | rate               | Pooled failure rate on resolved agent patches.      |

### `repos.json`

`{ schema_version, repos: RepoEntry[] }`.

| Field                                     | Type             | Meaning                  |
| ----------------------------------------- | ---------------- | ------------------------ |
| `repo`                                    | string           | `"owner/name"`.          |
| `n_instances`, `n_patches`                | int              |                          |
| `resolved`, `mrr`, `ready_given_resolved` | rate             | Pooled over submissions. |
| `ready_given_resolved_ci`                 | CI               |                          |
| `gold_ready_rate`                         | rate             |                          |
| `gate_fail_rates`                         | `{GateId: rate}` | Among resolved patches.  |

### `explorer/index.json`

`{ schema_version, instances: ExplorerIndexEntry[] }`.

| Field                                             | Type   | Meaning                                                |
| ------------------------------------------------- | ------ | ------------------------------------------------------ |
| `instance_id`                                     | string | SWE-bench id, also the file name of the detail file.   |
| `repo`, `title`                                   | string | `title` is a one-line problem summary.                 |
| `n_submissions`, `n_resolved`, `n_ready_resolved` | int    | Counts across submissions included in the detail file. |
| `gold_files`, `gold_changed_lines`                | int    | Size of the gold patch.                                |

### `explorer/<instance_id>.json`

| Field                          | Type                                         | Meaning                                                                                       |
| ------------------------------ | -------------------------------------------- | --------------------------------------------------------------------------------------------- |
| `instance_id`, `repo`, `title` | string                                       |                                                                                               |
| `problem`                      | string                                       | First paragraph of the issue, plain text.                                                     |
| `base_commit`                  | string                                       | Full SHA.                                                                                     |
| `created_at`                   | date                                         | PR creation date.                                                                             |
| `gold`                         | PatchReport                                  | The merged human patch and its gate results.                                                  |
| `submissions[]`                | PatchReport + `{submission, name, resolved}` | One entry per submission that produced a patch. `submission` matches `leaderboard.json` `id`. |

A **PatchReport** is `{ patch, verdict, score, gates, findings }`: `patch` is a unified
diff, `verdict` is `ready | review | block`, `score` is 0–100, `gates` maps every gate id to
`pass | warn | fail | skip`, and `findings[]` is
`{ gate, severity: "block"|"warn"|"info", message, path|null, line|null, rule|null }`
with `line` a **post-image** line number.

The explorer only needs a curated subset of instances (25–60 is plenty); keep each detail
file under ~300 kB.

## Replacing the fixtures with real data

1. Run the exporter so it writes the files above into `site/public/data/`, overwriting the
   fixtures (delete `public/data/explorer/*.json` first so stale instances do not linger).
2. Make sure `summary.json` has `"synthetic": false`.
3. `npm run build`. Nothing in the app needs to change.
