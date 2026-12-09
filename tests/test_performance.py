"""Performance smoke test: the study runs the engine on 38,000 patches, so a regression that makes
a typical patch several times slower must fail loudly. Bounds are generous to stay stable on
shared CI machines; the real-data target (median under 150 ms) is measured by
scripts/smoke_real_patches.py."""

import statistics
import time

from agentready.engine import check
from agentready.providers import DirectoryProvider
from tests.support import GATE_DIFFS, PROJECT, MemoryProvider


def test_fixture_patches_are_fast() -> None:
    provider = DirectoryProvider(PROJECT)
    patches = [path.read_text() for path in sorted(GATE_DIFFS.glob("*.diff"))]
    timings = []
    for patch in patches:
        started = time.perf_counter()
        check(patch, provider)
        timings.append(time.perf_counter() - started)
    assert statistics.median(timings) < 0.5


def test_edit_in_a_large_module_is_fast() -> None:
    functions = [
        f"def f{i}(x):\n    if x > {i}:\n        return x\n    return {i}\n\n" for i in range(800)
    ]
    source = "".join(functions)
    target = source.index("def f400")
    line = source[:target].count("\n") + 2
    patch = (
        f"--- a/big.py\n+++ b/big.py\n@@ -{line},3 +{line},3 @@\n"
        f"     if x > 400:\n-        return x\n+        return -x\n     return 400\n"
    )
    provider = MemoryProvider({"big.py": source.encode()})
    started = time.perf_counter()
    report = check(patch, provider)
    elapsed = time.perf_counter() - started
    assert report.gates[0].status == "pass"
    assert report.verdict == "ready"
    assert elapsed < 2.0
