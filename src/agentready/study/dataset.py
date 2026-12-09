"""Rebuild the 500 SWE-bench Verified instances from upstream git history.

Each SWE-bench instance id encodes a repository and a pull-request number
(``django__django-11099`` is PR 11099 of django/django). GitHub keeps every PR's
head commit at ``refs/pull/<n>/head``, so the instance can be reconstructed from
public git data alone:

* ``base_commit`` is the merge-base of the PR head and the default branch;
* the gold patch is ``git diff base..head`` restricted to non-test paths;
* the test patch is the same diff restricted to test paths.

The rebuilt base is then checked against the predictions themselves: most agent
patches carry ``index <old>..<new>`` lines, i.e. the blob hash of every file they
edited *as the agent saw it*. An instance is ``verified`` when those hashes match
the blobs at our base commit. When the merge-base is a few commits off we walk the
default branch forward until the agents' pre-images line up, which recovers the
exact commit SWE-bench used.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path

INDEX_RE = re.compile(
    r"^diff --git a/(?P<path>\S+) b/\S+\n"
    r"(?:(?:old|new) mode \d+\n|similarity index \d+%\n|rename (?:from|to) \S+\n)*"
    r"index (?P<old>[0-9a-f]{7,40})\.\.[0-9a-f]{7,40}",
    re.M,
)
TEST_DIRS = {"test", "tests", "testing"}
FORWARD_SEARCH = 400  # commits on the default branch to try after the merge-base


def is_test_path(path: str) -> bool:
    """SWE-bench's split between the gold patch and the test patch."""
    parts = path.split("/")
    name = parts[-1]
    return (
        any(p in TEST_DIRS for p in parts[:-1])
        or name.startswith("test_")
        or name.endswith("_test.py")
        or name == "conftest.py"
    )


@dataclass(frozen=True)
class InstanceRef:
    instance_id: str
    owner: str
    name: str
    pr: int

    @property
    def repo(self) -> str:
        return f"{self.owner}/{self.name}"

    @classmethod
    def parse(cls, instance_id: str) -> InstanceRef:
        owner, rest = instance_id.split("__", 1)
        name, pr = rest.rsplit("-", 1)
        return cls(instance_id, owner, name, int(pr))


@dataclass
class Instance:
    instance_id: str
    repo: str
    pr: int
    base_commit: str
    pr_head: str
    gold_base: str
    gold_head: str
    gold_strategy: str
    gold_patch: str
    test_patch: str
    gold_files: list[str]
    created_at: str
    verified: bool
    base_strategy: str
    preimage_checks: int = 0
    preimage_matches: int = 0
    notes: list[str] = field(default_factory=list)


class Repo:
    """Thin wrapper over a bare clone; every call is a plain ``git`` subprocess."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def git(self, *args: str, check: bool = True, input_: str | None = None) -> str:
        proc = subprocess.run(
            ["git", "-C", str(self.path), *args],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            input=input_,
            check=False,
        )
        if check and proc.returncode != 0:
            raise RuntimeError(f"git {' '.join(args[:3])}… failed: {proc.stderr.strip()[:300]}")
        return proc.stdout

    @property
    def default_branch(self) -> str:
        return self.git("symbolic-ref", "--short", "HEAD").strip()

    def fetch_prs(self, numbers: Iterable[int], batch: int = 60) -> None:
        missing = [n for n in sorted(set(numbers)) if not self.has_ref(f"refs/pr/{n}")]
        for i in range(0, len(missing), batch):
            specs = [f"+refs/pull/{n}/head:refs/pr/{n}" for n in missing[i : i + batch]]
            self.git("fetch", "--quiet", "origin", *specs)

    def has_ref(self, ref: str) -> bool:
        return bool(self.git("rev-parse", "--verify", "--quiet", ref, check=False).strip())

    def blob_at(self, commit: str, paths: list[str]) -> dict[str, str | None]:
        """Full blob hash of each path at ``commit`` (None if absent), in one call."""
        query = "".join(f"{commit}:{p}\n" for p in paths)
        out = self.git("cat-file", "--batch-check", input_=query, check=False).splitlines()
        result: dict[str, str | None] = {}
        for path, line in zip(paths, out, strict=False):
            parts = line.split()
            result[path] = parts[0] if len(parts) == 3 and parts[1] == "blob" else None
        return result


def preimage_claims(patches: Iterable[str]) -> dict[str, str]:
    """Majority pre-image hash per path, across agent patches.

    Agents that hand-write their diffs sometimes invent ``index`` hashes, so a single
    claim is weak evidence. We keep, per path, the most common 7-character prefix,
    and only when at least two patches agree on it (or it is the only claim).
    """
    per_path: dict[str, Counter[str]] = defaultdict(Counter)
    for patch in patches:
        for m in INDEX_RE.finditer(patch or ""):
            old = m.group("old")
            if set(old) != {"0"}:  # all-zero hash: the patch adds the file
                per_path[m.group("path")][old[:7]] += 1
    claims: dict[str, str] = {}
    for path, counts in per_path.items():
        (top, n), *rest = counts.most_common()
        if n >= 2 or not rest:
            claims[path] = top
    return claims


def score_base(repo: Repo, commit: str, claims: dict[str, str]) -> int:
    """Number of majority pre-image claims that hold at ``commit``."""
    if not claims:
        return 0
    blobs = repo.blob_at(commit, sorted(claims))
    return sum(1 for path, old in claims.items() if (blobs.get(path) or "").startswith(old))


def candidate_bases(repo: Repo, head: str) -> list[tuple[str, str]]:
    """Commits that could be the PR's base, most likely first.

    * If the PR head is not on the default branch, the merge-base is the natural base.
    * If it is (projects that rebase or fast-forward PRs, like Django), the base is one
      of the head's first-parent ancestors.
    * Long-lived PRs were sometimes rebased before SWE-bench recorded ``base.sha``;
      for those we also scan the default branch forward from the merge-base.
    """
    branch = repo.default_branch
    merge_base = repo.git("merge-base", head, branch).strip()
    out: list[tuple[str, str]] = []
    if merge_base != head:
        out.append((merge_base, "merge-base"))
    out += [
        (c, "head-ancestor")
        for c in repo.git("rev-list", "--first-parent", "--max-count=40", f"{head}~1").split()
    ]
    out += [
        (c, "forward-scan")
        for c in repo.git(
            "rev-list", "--first-parent", "--reverse", f"{merge_base}..{branch}"
        ).split()[:FORWARD_SEARCH]
    ]
    seen: set[str] = set()
    return [(c, s) for c, s in out if c != head and not (c in seen or seen.add(c))]


def choose_base(repo: Repo, head: str, claims: dict[str, str]) -> tuple[str, str, int, int]:
    """Pick the candidate base that best explains the agents' pre-images.

    Returns ``(commit, strategy, matches, checks)``. The first candidate that matches
    every claim wins; otherwise the best-scoring one, earliest on ties.
    """
    candidates = candidate_bases(repo, head)
    if not candidates:
        raise RuntimeError("no candidate base commit")
    total = len(claims)
    if total == 0:
        commit, strategy = candidates[0]
        return commit, strategy, 0, 0
    best = (-1, *candidates[0])
    for commit, strategy in candidates:
        hit = score_base(repo, commit, claims)
        if hit > best[0]:
            best = (hit, commit, strategy)
            if hit == total:
                break
    hit, commit, strategy = best
    return commit, strategy, hit, total


def gold_applies(repo: Repo, commit: str, gold_patch: str) -> bool:
    """Whether the gold patch applies cleanly at ``commit``.

    A base that already contains the fix (in full or in part) rejects the gold hunks;
    a base that merely predates unrelated later edits of the same files still accepts
    them, which plain blob equality would wrongly reject.
    """
    from agentready.context import build_files
    from agentready.providers import GitTreeProvider

    with GitTreeProvider(repo.path, commit) as provider:
        files = build_files(gold_patch, provider)
    return all(f.rejected_hunks == 0 and f.post is not None for f in files if f.status != "deleted")


def fix_free_base(
    repo: Repo,
    head: str,
    claims: dict[str, str],
    gold_patch: str,
    gold_base: str,
    base: str,
    strategy: str,
    hit: int,
) -> tuple[str, str, int]:
    """Re-pick the base so that it does not already contain the fix.

    When a PR landed through a merge or squash commit, the commits on its branch are
    candidates for the base, and some of them already carry part of the fix. A valid
    base is one the gold patch applies to; among valid candidates the one that best
    matches the agents' pre-images wins, and ``gold_base`` (fix-free by construction)
    wins ties.
    """
    if gold_applies(repo, base, gold_patch):
        return base, strategy, hit
    best = (score_base(repo, gold_base, claims), gold_base, "gold-base")
    for commit, how in candidate_bases(repo, head):
        score = score_base(repo, commit, claims)
        if score > best[0] and gold_applies(repo, commit, gold_patch):
            best = (score, commit, how)
    score, commit, how = best
    return commit, how, score


def gold_range(
    repo: Repo, ref: InstanceRef, head: str, base: str, strategy: str
) -> tuple[str, str, str]:
    """The commit range whose diff is the change the maintainers actually merged.

    ``git diff base..head`` is only right when the PR branch is clean. Branches that
    merged other branches in (release branches, ``main``) would drag unrelated files
    into the gold patch, so we prefer the change as it landed on the default branch:

    1. the merge commit that brought ``head`` into the default branch;
    2. ``base..head`` when the PR was rebased or fast-forwarded onto the branch;
    3. a squash or merge commit whose message references the PR number;
    4. ``merge-base..head`` as a last resort.
    """
    branch = repo.default_branch
    merges = repo.git(
        "rev-list", "--ancestry-path", "--merges", "--reverse", f"{head}..{branch}"
    ).split()
    if merges:
        first = merges[0]
        if head in repo.git("rev-list", "--parents", "-n", "1", first).split()[1:]:
            return f"{first}^1", first, "merge-commit"
    if strategy == "head-ancestor":
        return base, head, "rebased"
    pattern = rf"(Merge pull request #{ref.pr}\b|\(#{ref.pr}\))"
    hits = repo.git("log", branch, "-E", f"--grep={pattern}", "--format=%H", "-n", "1").split()
    if hits:
        return f"{hits[0]}^1", hits[0], "squash-commit"
    return repo.git("merge-base", head, branch).strip(), head, "merge-base"


def own_files(repo: Repo, start: str, end: str) -> set[str] | None:
    """Files touched by the PR's own commits, or None when the range has no merges.

    A PR branch that merged ``main`` or a release branch into itself carries those
    branches' changes in ``start..end``. Walking the first-parent chain and skipping
    merge commits leaves only the author's commits.
    """
    if not repo.git("rev-list", "--merges", "-n", "1", f"{start}..{end}").strip():
        return None
    out = repo.git(
        "log", "--first-parent", "--no-merges", "--format=", "--name-only", f"{start}..{end}"
    )
    return {f for f in out.splitlines() if f}


def split_diff(
    repo: Repo, start: str, end: str, branch_range: bool = False
) -> tuple[str, str, list[str]]:
    """Gold and test diffs for ``start..end``.

    ``branch_range`` marks a range that walks the PR branch itself (merge-base or fork
    point to head), where branches merged *into* the PR must be filtered out. A range
    ending in the landing merge commit is already exactly the PR's change.
    """
    files = [
        f for f in repo.git("diff", "--name-only", "--no-renames", start, end).splitlines() if f
    ]
    own = own_files(repo, start, end) if branch_range else None
    if own is not None:
        files = [f for f in files if f in own]
    gold_files = [f for f in files if not is_test_path(f)]
    test_files = [f for f in files if is_test_path(f)]

    def diff(paths: list[str]) -> str:
        return (
            repo.git("diff", "--no-renames", "--full-index", start, end, "--", *paths)
            if paths
            else ""
        )

    return diff(gold_files), diff(test_files), gold_files


def build_instance(repo: Repo, ref: InstanceRef, patches: list[str]) -> Instance:
    head = repo.git("rev-parse", f"refs/pr/{ref.pr}").strip()
    claims = preimage_claims(patches)
    base, strategy, hit, total = choose_base(repo, head, claims)
    start, end, gold_strategy = gold_range(repo, ref, head, base, strategy)
    gold, test, gold_files = split_diff(repo, start, end, gold_strategy == "merge-base")
    if not gold and strategy == "head-ancestor":
        # The PR's last commit only added tests (Django's "Refs #…" commits); the
        # fix sits one or two commits earlier on the same rebased branch.
        for depth in (2, 3, 4):
            start, end, gold_strategy = f"{head}~{depth}", head, "head-commits"
            gold, test, gold_files = split_diff(repo, start, end)
            if gold:
                base = repo.git("rev-parse", start).strip()
                hit = score_base(repo, base, claims)
                break
    if not gold:
        # Head already on the default branch through an intermediate branch: diff the
        # PR against the point where it forked from the line it was merged into.
        merges = repo.git(
            "rev-list", "--ancestry-path", "--merges", "--reverse", f"{head}..{repo.default_branch}"
        ).split()
        if merges:
            start = repo.git("merge-base", head, f"{merges[0]}^1").strip()
            end, gold_strategy = head, "fork-point"
            gold, test, gold_files = split_diff(repo, start, end, branch_range=True)
    if gold and gold_strategy in {"merge-commit", "squash-commit", "fork-point"}:
        base, strategy, hit = fix_free_base(repo, head, claims, gold, start, base, strategy, hit)
    created = repo.git("log", "-1", "--format=%cI", head).strip()
    notes = []
    if not gold:
        notes.append("empty gold patch")
    verified = bool(gold) and (total == 0 or hit / total >= 0.8)
    return Instance(
        instance_id=ref.instance_id,
        repo=ref.repo,
        pr=ref.pr,
        base_commit=base,
        pr_head=head,
        gold_base=repo.git("rev-parse", start).strip(),
        gold_head=repo.git("rev-parse", end).strip(),
        gold_strategy=gold_strategy,
        gold_patch=gold,
        test_patch=test,
        gold_files=gold_files,
        created_at=created,
        verified=verified,
        base_strategy=strategy,
        preimage_checks=total,
        preimage_matches=hit,
        notes=notes,
    )


def repo_dir(repos_root: Path, repo: str) -> Path:
    return repos_root / f"{repo.replace('/', '_')}.git"


def build_all(
    ids: list[str],
    patches_by_instance: dict[str, list[str]],
    repos_root: Path,
) -> Iterator[Instance]:
    by_repo: dict[str, list[InstanceRef]] = defaultdict(list)
    for iid in ids:
        ref = InstanceRef.parse(iid)
        by_repo[ref.repo].append(ref)
    for repo_name, refs in sorted(by_repo.items()):
        repo = Repo(repo_dir(repos_root, repo_name))
        repo.fetch_prs(r.pr for r in refs)
        for ref in refs:
            yield build_instance(repo, ref, patches_by_instance.get(ref.instance_id, []))


def write_jsonl(instances: Iterable[Instance], path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", encoding="utf-8") as fh:
        for inst in instances:
            fh.write(json.dumps(asdict(inst), ensure_ascii=False) + "\n")
            n += 1
    return n
