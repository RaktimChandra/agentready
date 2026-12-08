# AgentReady — Architecture

AgentReady answers one question about a code change written by an AI agent:
**would a careful maintainer merge this as-is?**

"Resolved" on SWE-bench means the hidden tests pass. It says nothing about whether
the change is scoped, clean, safe and reviewable. AgentReady measures those properties
with deterministic static gates, calibrates the gates against the human patches that
maintainers actually merged, and reports a verdict per patch.

The repository has three deliverables that share one engine:

| Deliverable | Who uses it | Entry point |
|---|---|---|
| `agentready` engine + CLI | developers, CI | `agentready check` |
| GitHub Action | teams reviewing agent PRs | `action/action.yml` |
| The study + site | researchers, buyers of coding agents | `agentready study …`, `site/` |

```
                ┌──────────────────────────── engine (src/agentready) ───────────────────────────┐
 patch.diff ──▶ │ diff.parse ─▶ workspace.materialise(pre, post) ─▶ gates[*].evaluate ─▶ scoring │ ─▶ Report
 base files ──▶ │                                  ▲ reference patch (optional, e.g. gold)        │    (json · md · sarif)
                └──────────────────────────────────┼────────────────────────────────────────────────┘
                                                   │
   study/dataset  ── public git history ──▶ instances.jsonl (base, gold, pre-image blobs)
   study/corpus   ── SWE-bench/experiments ──▶ predictions + resolved labels (76 submissions)
   study/run      ── engine × 38k patches ──▶ data/work/scores.parquet
   study/stats    ── bootstrap, rank tests, GLM ──▶ data/work/findings.json
   study/export   ──▶ site/public/data/*.json ──▶ site (static, deployed)
```

## 1. Engine

### 1.1 Inputs

* **Patch**: a unified diff (`git diff` format). Paths are repo-relative.
* **Pre-image provider**: something that returns the content of a path *before* the patch.
  * `GitTreeProvider(repo_path, rev)` — `git show rev:path` (works on bare repos).
  * `BlobProvider(repo_path)` — uses the `index <old>..<new>` line of each file diff to fetch the
    exact pre-image blob, falling back to a `GitTreeProvider`. This makes results exact even when
    the agent's base commit differs slightly from ours.
  * `DirectoryProvider(root)` — a working tree on disk (CLI default).
* **Reference patch** (optional): a trusted patch for the same task (in the study: the gold patch
  the maintainers merged). Gates that are *relative* (scope, churn, complexity) use it when present
  and fall back to absolute thresholds when it is absent.

### 1.2 Core types (`agentready.models`, pydantic v2, frozen)

```python
class FileChange:            # one file in a patch
    path: str                # post path (pre path for deletions)
    old_path: str | None
    status: Literal["modified", "added", "deleted", "renamed"]
    added: int; removed: int
    is_python: bool
    is_test: bool            # tests/…, test_*.py, *_test.py, conftest.py, testing/ dirs
    pre: str | None          # pre-image text (None for added)
    post: str | None         # post-image text (None for deleted)
    added_lines: list[tuple[int, str]]   # (post line number, text)
    removed_lines: list[tuple[int, str]] # (pre line number, text)

class PatchContext:
    files: list[FileChange]
    reference: "PatchContext | None"
    meta: dict[str, str]     # instance_id, submission, repo … (free-form)

class Finding:
    gate: str                # gate id, e.g. "AR-LINT"
    severity: Literal["block", "warn", "info"]
    message: str
    path: str | None = None
    line: int | None = None  # post-image line
    rule: str | None = None  # underlying tool rule (ruff code etc.)

class GateResult:
    gate: str
    status: Literal["pass", "warn", "fail", "skip"]
    findings: list[Finding]
    metrics: dict[str, float]   # numeric facts the gate measured (always filled, even on pass)

class Report:
    schema_version: Literal["1.0"]
    verdict: Literal["ready", "review", "block"]
    score: float                # 0–100
    gates: list[GateResult]
    stats: dict[str, float]     # files, added, removed, churn …
    meta: dict[str, str]
```

### 1.3 Gates

Every gate is a class with `id`, `title`, `kind` (`hard` or `soft`) and
`evaluate(ctx: PatchContext, policy: Policy) -> GateResult`. Gates never raise; internal errors become
`status="skip"` with an `info` finding. Gates are pure functions of their inputs (no network, no
clock) so the study is reproducible byte for byte.

| ID | Kind | Fails when (default policy) | Metrics |
|---|---|---|---|
| `AR-APPLY` | hard | the patch does not apply to the pre-images, or is empty | `hunks`, `rejected_hunks` |
| `AR-SYNTAX` | hard | any post-image `.py` file fails `ast.parse` (and the pre-image parsed) | `files_checked` |
| `AR-SCRATCH` | hard | patch **adds** a scratch artefact: `reproduce*.py`, `repro*.py`, `debug*.py`, `scratch*`, `test_*.py`/`*_test.py` at repo root, `*.orig`, `*.rej`, `*.bak`, `*.log`, notebooks, `.DS_Store`, or any new top-level file the reference did not add | `scratch_files` |
| `AR-TESTS` | soft→hard | edits an **existing** test file (warn); deletes or weakens an assertion in an existing test (fail) | `test_files_touched`, `assertions_removed` |
| `AR-DEBUG` | hard | added non-test lines contain `print(` / `pprint(` (only if the pre-image file had no `print(`), `breakpoint()`, `pdb.set_trace`, `import pdb`, `ipdb`, `console.log` | `debug_statements` |
| `AR-LINT` | hard | ruff reports a **new** violation in a correctness family (`F`, `E9`, `PLE`) on the post-image that is absent from the pre-image | `new_correctness`, `new_style` |
| `AR-SECURITY` | hard | ruff `S` (flake8-bandit) reports a new finding of a high-signal rule (`S102 S103 S104 S105 S106 S107 S108 S113 S301 S307 S310 S324 S501 S506 S602 S604 S605 S608 S701`) | `new_security` |
| `AR-COMPLEXITY` | soft | max cyclomatic-complexity increase over touched functions exceeds `max(policy.cc_abs, 2 × reference delta)`; or a touched function's CC goes over `policy.cc_ceiling` (default 15) when it was below | `cc_delta_max`, `cc_delta_sum`, `mi_delta` |
| `AR-SCOPE` | soft | touches non-test source files the reference did not touch (warn per file); with no reference: touches > `policy.max_files` source files | `extra_files`, `files_touched` |
| `AR-CHURN` | soft | changed lines > `policy.churn_ratio` (default 3.0) × reference changed lines and > `policy.churn_min` (default 20) | `churn`, `churn_ratio` |
| `AR-STYLE` | soft | added lines introduce new ruff style findings (`E`, `W`, `I`, `UP` … minus correctness), commented-out code, or `TODO/FIXME/XXX/HACK` markers | `new_style`, `commented_code`, `todo_markers` |
| `AR-API` | soft | a public (non-underscore) top-level function/method/class signature changes or disappears, and the reference does not make the same change | `public_api_changes` |

Delta semantics: tool findings are matched between pre- and post-image by `(rule, normalised source
line text)`, not by line number, so moved code does not count as new.

### 1.4 Scoring (`agentready.scoring`)

```
verdict = "block"  if any hard gate fails (AR-APPLY, AR-SYNTAX, AR-SCRATCH, AR-DEBUG, AR-LINT, AR-SECURITY, AR-TESTS[fail])
        = "review" if any soft gate warns / fails
        = "ready"  otherwise
score   = 100 − Σ penalty(gate)  (clipped to [0,100]); penalties come from the policy file.
```

Policies are TOML (`src/agentready/policies/default.toml`, `strict.toml`, `lenient.toml`). The study
reports results under all three to show the ranking is not an artefact of one threshold choice.

### 1.5 CLI (`agentready.cli`, typer)

```
agentready check PATCH [--repo PATH] [--base REV] [--reference PATCH] [--policy NAME|FILE]
                       [--format text|json|markdown|sarif] [--output FILE] [--fail-on block|review]
agentready gates                         # list gates with descriptions
agentready study build-dataset …         # see §2
agentready study score …
agentready study analyse …
agentready study export …
```

Exit codes: 0 ready, 1 review (only with `--fail-on review`), 2 block, 3 usage/internal error.

### 1.6 Report formats

* JSON — `Report.model_dump_json()`; stable `schema_version`.
* Markdown — PR-comment ready: verdict badge line, score, gate table, top findings with file:line.
* SARIF 2.1.0 — one `run`, one `rule` per gate, results for each finding (GitHub code scanning).

## 2. The study

### 2.1 Data sources (all public)

* **Predictions**: `SWE-bench/experiments`, `evaluation/verified/*/all_preds.jsonl`, recovered from
  the repository's git history (patches later moved to S3). 76 submissions, 2023-10 → 2025-05.
* **Resolved labels**: `evaluation/verified/*/results/results.json` (`resolved` list).
* **Instances** (500, SWE-bench Verified): ids from the leaderboard; for each instance we rebuild
  `base_commit` and the gold patch from the upstream repository's git history:
  `refs/pull/<N>/head` → merge-base with the default branch → `git diff merge_base..pr_head`
  restricted to non-test paths = gold; test paths = test patch. Every rebuilt instance is checked:
  the agents' `index` pre-image hashes must match blobs at `base_commit`.

### 2.2 Files (`data/work/`)

* `instances.jsonl` — `{instance_id, repo, pr, base_commit, gold_patch, test_patch, created_at, verified}`
* `predictions.parquet` — `{submission, instance_id, patch, resolved}`
* `submissions.json` — `{id, name, date, org, kind ("rag"|"agent"), open_weights, resolved_rate}`
* `scores.parquet` — one row per (submission, instance) with verdict, score, per-gate status and metrics
  (wide columns `g_<gate>_status`, `m_<metric>`), plus the same for `submission = "gold"`.
* `findings.json` — every statistic the site and the write-up quote, with CIs.

### 2.3 Analyses (`agentready.study.stats`)

1. **Merge-Ready Rate** (MRR) = P(resolved ∧ verdict = ready) per submission, with 95 % bootstrap CIs
   (10 000 resamples of instances; paired across submissions).
2. **Readiness of resolved patches** = P(ready | resolved).
3. **Rank agreement**: Kendall τ_b between resolved-rate and MRR rankings, bootstrap CI; list of rank
   shifts.
4. **Gate prevalence** among resolved patches, per gate × submission (heatmap), and per repository.
5. **Gold calibration**: the same gates on the 500 gold patches. A gate whose gold failure rate is
   above 5 % is reported as such and its threshold is not tuned on agent data.
6. **Trend**: logistic regression `ready ~ release_date + kind + repo` on resolved patches with
   instance-clustered standard errors.
7. **Paired agent-vs-gold contrasts** on churn, files touched and complexity delta (Wilcoxon signed-rank,
   effect size r).
8. **Policy sensitivity**: all of the above under `lenient`, `default`, `strict`.

## 3. Site (`site/`)

Static, no backend. Vite + React + TypeScript; charts with D3. Data comes from
`site/public/data/`:

* `summary.json` — headline numbers + `findings.json` subset.
* `leaderboard.json` — per submission: name, org, date, kind, resolved, mrr, ready_given_resolved,
  CIs, rank_resolved, rank_mrr, gate_fail_rates {gate: rate}.
* `gates.json` — gate catalogue + gold calibration rates.
* `repos.json` — per repository breakdown.
* `explorer/index.json` — list of instances with short problem title and counts.
* `explorer/<instance_id>.json` — gold patch, and per submission: patch, resolved, verdict, score,
  findings (gate, severity, message, path, line).

Pages: Overview (headline + "two leaderboards" slope chart) · Leaderboard · Gates (heatmap +
calibration) · Explorer (side-by-side agent vs gold diff with inline findings) · Method · Use it
(CLI + Action).

## 4. Quality bar

* `ruff check` and `ruff format --check` clean; `mypy --strict` on `src/agentready` (study excluded).
* Unit tests per gate with hand-written diffs (positive and negative cases), property tests for the
  diff parser, golden-file tests for the three report formats, an end-to-end CLI test.
* CI: lint, type-check, tests on Python 3.11–3.13; site build; Pages deploy on `main`.
