# AgentReady

**Would a maintainer merge what the agent wrote?**

SWE-bench counts a task as solved when the hidden tests pass. That is a statement about
behaviour, not about whether the change could be merged. AgentReady checks the other half:
scope, hygiene, safety and reviewability. It runs twelve deterministic merge gates and
calibrates them against the human patches that maintainers actually merged.

It ships as three things that share one engine:

* **a CLI**: `agentready check change.diff` returns *ready*, *review* or *block*, with findings
  at `file:line`, as text, JSON, Markdown or SARIF;
* **a GitHub Action** that runs the gates on every pull request and leaves one summary comment;
* **a study** of 38,000 patches from 76 public SWE-bench Verified submissions, with an
  interactive site: **https://raktimchandra.github.io/agentready/**

## What the study found

All numbers come from `data/work/findings-default.json`, produced by `agentready study analyse`.
Intervals are 95 % paired bootstrap CIs over the 500 tasks.

| | |
|---|---|
| Patches that resolve their task | **42.2 %** (39.4–44.9) |
| Patches that resolve their task *and* are merge-ready | **24.5 %** (22.4–26.5) |
| Resolved patches that are merge-ready | **58.0 %** (56.0–59.8) |
| Maintainers' merged patches that pass the same gates | **93.0 %** (90.6–95.2) |
| Kendall τ between the "% resolved" and "merge-ready" rankings | **0.35** (0.32–0.37) |

* **Passing the tests is not the same as being mergeable.** Of 16,037 resolved patches,
  21 % would be blocked outright and 21 % sent back for changes. Scored exactly like the gold
  patches (no reference patch), resolved agent patches clear the gates 64 % of the time,
  against 93 % for the human patches.
* **Newer agents leave more behind.** Readiness of resolved patches fell from 81 % for
  submissions in the first half of 2024 to 50 % in the first half of 2025. Over the same period
  the share of resolved patches that commit a reproduction or scratch script (`reproduce.py`,
  `test_edge_cases.py`, `test_settings.py` …) rose from 4 % to 23 %. Each later year multiplies
  the odds of a resolved patch being ready by 0.32 (0.28–0.37), controlling for repository and
  scaffold type. Stripping the scratch files alone would lift readiness to 70 %.
* **The leaderboard reorders.** 73 of 76 submissions change rank when ranked by merge-ready rate
  (median move: 16 places). Nemotron-CORTEXA leads both rankings. Factory Code Droid rises from
  53rd to 27th: 92 % of its resolved patches are ready. Amazon Q Developer Agent (v20250405-dev)
  falls from 4th to 73rd: 326 of the 327 patches it resolves strip the final newline from the files
  they edit, so none clears the style gate. All of them would still be merged after a trivial fix,
  which is why the site shows each submission's ready / review / block mix next to its rank.
* **The gates are not simply strict.** No hard gate fails on any of the 500 human patches. The
  soft gates fire on 0.2–2.4 % of them.

The conclusion does not hinge on thresholds. On a shared random sample of 150 tasks, the share of
resolved patches that are ready is 66 % under the `lenient` policy, 58 % under `default` and 45 %
under `strict`. Kendall τ between the two rankings stays between 0.33 and 0.46.

## Install

```bash
pipx install git+https://github.com/RaktimChandra/agentready
agentready gates          # the twelve gates and what they check
```

Python 3.11+. The engine depends on ruff, radon, unidiff, pydantic and typer; nothing calls
the network.

## Use

```bash
git diff origin/main... > change.diff
agentready check change.diff --repo . --base origin/main
agentready check change.diff --reference human.diff --policy strict --format markdown
agentready check change.diff --format sarif --output agentready.sarif --fail-on review
```

Exit codes: `0` ready · `1` review (only with `--fail-on review`) · `2` block · `3` usage error.

### GitHub Action

```yaml
# .github/workflows/agentready.yml
on: pull_request
permissions:
  contents: read
  pull-requests: write
jobs:
  merge-gates:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0 }
      - uses: RaktimChandra/agentready/action@main
        with:
          policy: default   # lenient | default | strict | path/to/policy.toml
          fail-on: block    # or review
```

## The gates

| Gate | Kind | Blocks or warns when |
|---|---|---|
| `AR-APPLY` | hard | the patch does not apply, or is empty |
| `AR-SYNTAX` | hard | a touched Python file no longer parses |
| `AR-SCRATCH` | hard | it commits reproduction scripts, scratch directories, `.orig/.rej`, notebooks or compiled files |
| `AR-TESTS` | hard/soft | it removes or weakens an assertion in an existing test (block); edits existing test lines (warn) |
| `AR-DEBUG` | hard | `print()`, `breakpoint()` or `pdb` left in library code |
| `AR-LINT` | hard | new undefined names, duplicate definitions, syntax-class errors |
| `AR-SECURITY` | hard | new high-signal bandit findings (`exec`, `shell=True`, unsafe YAML/pickle, weak hashes …) |
| `AR-COMPLEXITY` | soft | a touched function grows far more complex than the maintainers' version |
| `AR-SCOPE` | soft | it edits source files the maintainers did not touch |
| `AR-CHURN` | soft | it changes more than 3× the maintainers' lines |
| `AR-STYLE` | soft | new style findings, unused imports, commented-out code, TODO markers |
| `AR-API` | soft | a public signature breaks where the maintainers' did not |

Findings are "new" only by count: a rule that already fired *n* times in a file has to fire more
than *n* times after the patch. Moving code around does not create findings. Thresholds live in
TOML policies (`src/agentready/policies/`).

## How the study works

1. **Predictions.** The `all_preds.jsonl` of 76 SWE-bench Verified submissions (2023-10 to
   2025-05) are recovered from the git history of
   [SWE-bench/experiments](https://github.com/SWE-bench/experiments). The files were later moved
   to S3, but the committed versions are still in git. Resolved labels come from each
   submission's `results.json`.
2. **Tasks.** The 500 tasks are rebuilt from the upstream repositories' public git history, with no
   dataset download. `refs/pull/<n>/head` gives the PR. The gold patch is the change as it landed
   (merge commit, rebased commits or squash commit). The base commit is the candidate where the
   agents' own `index` pre-image hashes hold and the gold patch still applies. 478 of 500 tasks are
   verified this way; the headline numbers move by less than 0.1 point without the rest.
3. **Scoring.** Every agent patch is checked against the exact file versions it was written
   against: each file's pre-image is read by the blob hash in the patch itself. The gold patch is
   the reference. That is 38,500 patches at a median of 42 ms each.
4. **Validation.** Before the final run, an independent audit hand-judged 519 gate decisions on
   gold and agent patches. The gates were then revised so that no hard gate fires on gold, and the
   audit's false-positive patterns became regression tests.
5. **Statistics.** Paired bootstrap over tasks (10,000 resamples), Kendall τ_b, logistic
   regression with task-clustered errors, and Wilcoxon signed-rank for agent-vs-gold contrasts.

Full provenance: [docs/DATA.md](docs/DATA.md). Design: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### Reproduce

```bash
pip install -e ".[study]"
agentready study fetch            # predictions + 12 bare clones (~1.6 GB)
agentready study build-dataset    # 500 tasks from git history
agentready study score            # 38,500 patches; resumable
agentready study analyse
agentready study export --out site/public/data
```

## Limitations

* Static gates cannot see semantic regressions. A patch the gates call *ready* can still be wrong
  in ways only tests or a reviewer would catch.
* Scratch files are counted as part of the patch because that is what each submission handed in.
  A production agent might clean up before opening a PR, so the counterfactual without scratch
  files is reported next to the headline.
* Gold patches cannot calibrate the reference-relative gates (scope, churn) or `AR-TESTS`: gold
  excludes test files by construction.
* Submissions after May 2025 keep their patches only on S3 and are not included.

## Development

```bash
pip install -e ".[dev,study]"
ruff check src tests && ruff format --check src tests && mypy && pytest
cd site && npm ci && npm run dev
```

MIT licence. © 2026 Raktim Chandra.
