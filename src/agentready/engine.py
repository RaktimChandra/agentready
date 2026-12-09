"""The engine's entry points: check one patch, or a batch of them."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from functools import lru_cache

from agentready.context import build_context, build_files
from agentready.gates import GATES
from agentready.gates.churn import source_churn
from agentready.models import PatchContext, Policy, Report
from agentready.providers import PreImageProvider
from agentready.scoring import score, verdict


def check(
    patch_text: str,
    provider: PreImageProvider,
    reference_text: str | None = None,
    policy: Policy | None = None,
    meta: Mapping[str, str] | None = None,
    *,
    reference_provider: PreImageProvider | None = None,
) -> Report:
    """Run every gate on one patch and score it.

    `reference_provider` supplies the reference patch's pre-images when they come from a
    different commit than the patch's; it defaults to `provider`.
    """
    policy = policy or Policy.load()
    ctx = build_context(
        patch_text,
        provider,
        reference_text,
        reference_provider=reference_provider,
        meta=meta,
        max_fuzz=policy.max_fuzz,
    )
    return evaluate(ctx, policy)


def evaluate(ctx: PatchContext, policy: Policy) -> Report:
    """Run every gate on an already-built context and score it."""
    results = [gate.evaluate(ctx, policy) for gate in GATES]
    return Report(
        verdict=verdict(results),
        score=score(results, policy),
        gates=results,
        stats=patch_stats(ctx),
        meta={"policy": policy.name, **ctx.meta},
    )


def patch_stats(ctx: PatchContext) -> dict[str, float]:
    added = sum(change.added for change in ctx.files)
    removed = sum(change.removed for change in ctx.files)
    return {
        "files": float(len(ctx.files)),
        "python_files": float(sum(change.is_python for change in ctx.files)),
        "test_files": float(sum(change.is_test for change in ctx.files)),
        "hunks": float(sum(change.hunks for change in ctx.files)),
        "added": float(added),
        "removed": float(removed),
        "churn": float(added + removed),
        "source_churn": float(source_churn(ctx)),
    }


@dataclass(frozen=True)
class Job:
    """One patch to check in a batch."""

    patch: str
    provider: PreImageProvider
    reference: str | None = None
    meta: Mapping[str, str] = field(default_factory=dict)
    reference_provider: PreImageProvider | None = None


def check_many(
    jobs: Iterable[Job], policy: Policy | None = None, reference_cache: int = 64
) -> Iterator[Report]:
    """Check patches lazily, in order.

    In the study each reference (gold) patch is shared by dozens of submissions, so reference
    contexts, and whatever gates memoise on them, are built once per (provider, reference) pair.
    """
    policy = policy or Policy.load()

    @lru_cache(maxsize=reference_cache)
    def reference_context(text: str, provider: PreImageProvider) -> PatchContext:
        return PatchContext(files=build_files(text, provider, policy.max_fuzz))

    for job in jobs:
        files = build_files(job.patch, job.provider, policy.max_fuzz)
        reference = None
        if job.reference is not None:
            reference = reference_context(job.reference, job.reference_provider or job.provider)
        yield evaluate(PatchContext(files=files, reference=reference, meta=dict(job.meta)), policy)
