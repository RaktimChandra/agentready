"""One ruff run per patch, and the findings the patch introduces.

AR-LINT, AR-SECURITY and AR-STYLE all read ruff output, so ruff runs once per patch over a
temporary tree holding `pre/` and `post/` copies of every touched Python file (process start-up
dominates ruff's cost on small inputs). A post-image finding is *new* when no pre-image finding
has the same rule on the same normalised source line; matching by text rather than line number
means code that merely moved is not blamed on the patch.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from ruff.__main__ import find_ruff_bin

from agentready.models import FileChange, PatchContext, Policy

COMMENTED_OUT_CODE = "ERA001"
_LINE_BREAK = re.compile(r"\r\n|\r|\n")
_CODE = re.compile(r"([A-Z]+)(\d*)")


@dataclass(frozen=True, slots=True)
class LintFinding:
    path: str
    line: int
    rule: str
    message: str


def new_findings(ctx: PatchContext, policy: Policy) -> list[LintFinding]:
    """Findings present in the post-images but not in the pre-images (cached per context)."""
    options = _options(policy)
    return ctx.memo("ruff " + " ".join(options), lambda: _new_findings(ctx, options))


def matches(rule: str, selectors: list[str]) -> bool:
    """Ruff-style selection: `E` selects `E711` and `E902` but not `ERA001`; `E9` only `E9xx`."""
    return _specificity(rule, selectors) >= 0


def _specificity(rule: str, selectors: list[str]) -> int:
    """Length of the most specific selector that selects `rule`, or -1 if none does."""
    code = _CODE.fullmatch(rule)
    if code is None:
        return -1
    best = -1
    for selector in selectors:
        wanted = _CODE.fullmatch(selector)
        if wanted and code[1] == wanted[1] and code[2].startswith(wanted[2]):
            best = max(best, len(selector))
    return best


def _options(policy: Policy) -> list[str]:
    select = [
        *policy.lint_correctness,
        *policy.lint_style,
        *policy.security_rules,
        COMMENTED_OUT_CODE,
    ]
    options = [f"--target-version={policy.ruff_target_version}", f"--select={','.join(select)}"]
    if policy.lint_style_ignore:
        options.append(f"--ignore={','.join(policy.lint_style_ignore)}")
    return options


def _new_findings(ctx: PatchContext, options: list[str]) -> list[LintFinding]:
    files = [change for change in ctx.files if change.is_python and change.post is not None]
    if not files:
        return []
    raw = _run_ruff(files, options)
    new: list[LintFinding] = []
    for change in files:
        pre_lines = _lines(change.pre)
        post_lines = _lines(change.post)
        before = Counter(_key(pre_lines, f) for f in raw.get(("pre", change.pre_path), []))
        for finding in raw.get(("post", change.path), []):
            key = _key(post_lines, finding)
            if before[key] > 0:
                before[key] -= 1
            else:
                new.append(finding)
    return sorted(new, key=lambda f: (f.path, f.line, f.rule))


def _lines(source: str | None) -> list[str]:
    return _LINE_BREAK.split(source or "")


def _key(lines: list[str], finding: LintFinding) -> tuple[str, str]:
    """Match key: the rule and the whitespace-normalised source line it points at.

    Takes the file's lines pre-split: splitting per finding was quadratic on large
    modules with thousands of style findings.
    """
    text = lines[finding.line - 1] if 0 < finding.line <= len(lines) else ""
    return finding.rule, " ".join(text.split())


def _run_ruff(
    files: list[FileChange], options: list[str]
) -> dict[tuple[str, str], list[LintFinding]]:
    """Ruff findings keyed by (`"pre"` or `"post"`, repo-relative path)."""
    with tempfile.TemporaryDirectory(prefix="agentready-") as tmp:
        root = Path(tmp)
        targets = []
        for change in files:
            for side, path, text in (
                ("pre", change.pre_path, change.pre),
                ("post", change.path, change.post),
            ):
                if text is None:
                    continue
                target = root / side / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(text.encode("utf-8", "surrogateescape"))
                targets.append(str(target))
        command = [
            _ruff_binary(),
            "check",
            "--output-format=json",
            "--no-cache",
            "--isolated",
            "--exit-zero",
            *options,
            "--",
            *targets,
        ]
        output = subprocess.run(command, capture_output=True, check=True, cwd=root).stdout
        return _group(json.loads(output), root.resolve())


def _group(
    results: list[dict[str, object]], root: Path
) -> dict[tuple[str, str], list[LintFinding]]:
    grouped: dict[tuple[str, str], list[LintFinding]] = {}
    for result in results:
        rule = result.get("code")
        location = result.get("location")
        if not isinstance(rule, str) or not isinstance(location, dict):
            continue  # syntax errors carry no rule code; AR-SYNTAX owns those
        side, _, path = (
            Path(str(result["filename"])).resolve().relative_to(root).as_posix().partition("/")
        )
        finding = LintFinding(path, int(location["row"]), rule, str(result.get("message", "")))
        grouped.setdefault((side, path), []).append(finding)
    return grouped


@cache
def _ruff_binary() -> str:
    """The ruff executable that ships with the installed `ruff` package, else the one on PATH."""
    try:
        return str(find_ruff_bin())
    except FileNotFoundError:
        found = shutil.which("ruff")
        if found is None:
            raise RuntimeError("ruff is not installed") from None
        return found


def correctness(findings: list[LintFinding], policy: Policy) -> list[LintFinding]:
    return [f for f in findings if _family(f.rule, policy) == "correctness"]


def style(findings: list[LintFinding], policy: Policy) -> list[LintFinding]:
    return [f for f in findings if _family(f.rule, policy) == "style"]


def _family(rule: str, policy: Policy) -> str | None:
    """The family whose most specific selector claims `rule`, as ruff resolves select lists:
    `E9` (correctness) beats `E` (style) for `E902`, and `F401` (style) beats `F` for `F401`.
    Ties go to correctness."""
    hard = _specificity(rule, policy.lint_correctness)
    soft = _specificity(rule, policy.lint_style)
    if hard < 0 and soft < 0:
        return None
    return "correctness" if hard >= soft else "style"
