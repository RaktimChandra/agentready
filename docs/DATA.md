# Data provenance

Every input to the study is public and pinned to git objects. Nothing is scraped from
web pages and nothing depends on a mutable bucket.

## Predictions (76 submissions, 38,000 patches)

[SWE-bench/experiments](https://github.com/SWE-bench/experiments) is where leaderboard
submissions are filed. In 2025 the project moved logs and predictions to S3, but every
`evaluation/verified/<submission>/all_preds.jsonl` committed before the move is still in
the repository history. `agentready.study.fetch.recover` lists each file's deleting
commit with `git log --diff-filter=D` and reads it from that commit's parent.

That yields 76 SWE-bench Verified submissions dated 2023-10-10 to 2025-05-22: six
retrieval-augmented baselines and 70 agent systems. Newer submissions keep their patches
only on S3 and are out of scope.

Resolved labels come from each submission's `results/results.json` (`resolved` list);
display names, organisations and flags from `metadata.yaml`.

## Instances (500)

SWE-bench Verified's instance ids encode the repository and PR number. For each of the
500 ids `agentready.study.dataset` rebuilds the task from the upstream repository:

| Field | How it is derived |
|---|---|
| `pr_head` | `refs/pull/<n>/head`, fetched from GitHub over git |
| `base_commit` | the candidate (merge-base, first-parent ancestors of the head, or commits after the merge-base) at which the agents' own `index` pre-image hashes hold; per path, only the majority hash across agents counts, because some agents write invented hashes |
| gold patch | the change as it landed: the merge commit that brought the PR in, the rebased commits, a squash commit referencing `#<n>`, or the PR's own commits relative to its fork point (in that order) — restricted to non-test paths |
| test patch | the same range restricted to test paths |

`verified` is true when the gold patch is non-empty and at least 80 % of the majority
pre-image hashes hold at `base_commit`. 475 of 500 instances are verified; the rest are kept
and the headline numbers are reported both with and without them.

The engine never needs the base commit to be exact for agent patches: it reads each
file's pre-image by the blob hash in the patch's own `index` line and falls back to
`base_commit` only for patches without one.

## Rebuilding from scratch

```bash
pip install -e ".[study]"
agentready study fetch --raw data/raw --repos data/repos   # ~1.6 GB of bare clones
agentready study build-dataset --raw data/raw --repos data/repos --out data/work/instances.jsonl
```
