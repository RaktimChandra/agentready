# Study results

The outputs of `agentready study score` and `agentready study analyse` for the published run
(default policy, 9 Dec 2026). They are committed so every number in the README and on the
site can be checked without re-running the pipeline.

| File | What it is |
|---|---|
| `instances.jsonl` | The 500 rebuilt SWE-bench Verified tasks: base commit, gold patch, test patch, provenance |
| `scores-default.parquet` | One row per (submission, task), 38,500 rows: resolved label, verdict, score, every gate's status and metrics |
| `findings-default.json` | Every statistic quoted in the README and on the site, with bootstrap CIs |
| `sensitivity/findings-*.json` | The same statistics under the lenient, default and strict policies on a shared sample of 150 tasks |

```python
import pandas as pd
scores = pd.read_parquet("results/scores-default.parquet")
resolved = scores[(scores.submission != "gold") & scores.resolved]
print((resolved.verdict == "ready").mean())  # 0.580
```
