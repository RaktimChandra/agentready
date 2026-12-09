"""One ruff run per patch, and the findings the patch introduces.

AR-LINT, AR-SECURITY and AR-STYLE all read ruff output, so ruff runs once per patch over a
temporary tree holding `pre/` and `post/` copies of every touched Python file (process start-up
dominates ruff's cost on small inputs).

Newness is decided by count: for each file and rule, the patch introduced as many findings as the
post-image has more than the pre-image. Matching individual findings by line text called any
edit of an already-offending line "new" (an existing `shell=True` call re-indented, an import
block whose first line changed); counting does not. Which findings are reported as the new ones
is then chosen by preference: those on lines the patch added, and among those, lines whose text
the pre-image did not already flag.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

from ruff.__main__ import find_ruff_bin

from agentready.models import FileChange, PatchContext, Policy

COMMENTED_OUT_CODE = "ERA001"
REDEFINITION = "F811"
_DEFINITION = re.compile(r"(?:async\s+def|def|class)\s")
_LINE_BREAK = re.compile(r"\r\n|\r|\n")
_CODE = re.compile(r"([A-Z]+)(\d*)")


@dataclass(frozen=True, slots=True)
class LintFinding:
    path: str
    line: int
    rule: str
    message: str
    code: str = ""  # the stripped post-image line, filled in for introduced findings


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
        before = raw.get(("pre", change.pre_path), [])
        after = raw.get(("post", change.path), [])
        new += _introduced(change, before, after)
    return sorted(new, key=lambda f: (f.path, f.line, f.rule))


def _introduced(
    change: FileChange, before: list[LintFinding], after: list[LintFinding]
) -> list[LintFinding]:
    """The post-image findings that account for each rule's increase in count."""
    pre_lines, post_lines = _lines(change.pre), _lines(change.post)
    pre_counts = Counter(f.rule for f in before)
    pre_keys = {_key(pre_lines, f) for f in before}
    added = {line for line, _ in change.added_lines}
    by_rule: dict[str, list[LintFinding]] = {}
    for finding in after:
        by_rule.setdefault(finding.rule, []).append(finding)
    introduced: list[LintFinding] = []
    for rule, findings in by_rule.items():
        excess = len(findings) - pre_counts[rule]
        if excess <= 0:
            continue
        ranked = sorted(
            findings,
            key=lambda f: (
                f.line not in added,
                _key(post_lines, f) in pre_keys,
                f.line,
            ),
        )
        introduced += [replace(f, code=_text(post_lines, f.line)) for f in ranked[:excess]]
    return introduced


def _lines(source: str | None) -> list[str]:
    return _LINE_BREAK.split(source or "")


def _key(lines: list[str], finding: LintFinding) -> tuple[str, str]:
    """The rule and the whitespace-normalised source line a finding points at.

    Takes the file's lines pre-split: splitting per finding was quadratic on large
    modules with thousands of style findings.
    """
    return finding.rule, " ".join(_text(lines, finding.line).split())


def _text(lines: list[str], line: int) -> str:
    return lines[line - 1].strip() if 0 < line <= len(lines) else ""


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
    return [f for f in findings if _family(f, policy) == "correctness"]


def style(findings: list[LintFinding], policy: Policy) -> list[LintFinding]:
    return [f for f in findings if _family(f, policy) == "style"]


def _family(finding: LintFinding, policy: Policy) -> str | None:
    family = _selected_family(finding.rule, policy)
    if family == "correctness" and finding.rule == REDEFINITION:
        # A duplicate def/class silently discards the first definition; a repeated import
        # (a local `import re` shadowing the module-level one) is merely redundant.
        return "correctness" if _DEFINITION.match(finding.code) else "style"
    return family


def _selected_family(rule: str, policy: Policy) -> str | None:
    """The family whose most specific selector claims `rule`, as ruff resolves select lists:
    `E9` (correctness) beats `E` (style) for `E902`, and `F401` (style) beats `F` for `F401`.
    Ties go to correctness."""
    hard = _specificity(rule, policy.lint_correctness)
    soft = _specificity(rule, policy.lint_style)
    if hard < 0 and soft < 0:
        return None
    return "correctness" if hard >= soft else "style"
