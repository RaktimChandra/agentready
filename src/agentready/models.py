"""Core data types shared by the engine, the gates and the report renderers.

Every model is frozen: a patch context is built once and then read by twelve independent gates,
and reports are written to disk for the study, so nothing downstream may mutate them.
"""

from __future__ import annotations

import tomllib
from collections.abc import Callable
from importlib import resources
from pathlib import Path
from typing import Literal, TypeVar, cast

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

FileStatus = Literal["modified", "added", "deleted", "renamed"]
Severity = Literal["block", "warn", "info"]
GateStatus = Literal["pass", "warn", "fail", "skip"]
Verdict = Literal["ready", "review", "block"]

T = TypeVar("T")

_POLICIES = resources.files("agentready") / "policies"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ApplyIssue(_Frozen):
    """Why (part of) a file diff could not be applied to its pre-image."""

    message: str
    line: int | None = None


class FileChange(_Frozen):
    """One file of a patch, with both images materialised."""

    path: str
    old_path: str | None = None
    status: FileStatus
    added: int = 0
    removed: int = 0
    is_python: bool
    is_test: bool
    pre: str | None = None
    post: str | None = None
    added_lines: list[tuple[int, str]] = []
    removed_lines: list[tuple[int, str]] = []
    is_binary: bool = False
    hunks: int = 0
    rejected_hunks: int = 0
    apply_issues: list[ApplyIssue] = []
    # For an added file below the root: is its top-level directory new to the repository?
    # None when the file is at the root, is not added, or the provider cannot tell.
    new_top_directory: bool | None = None

    @property
    def pre_path(self) -> str:
        """Path of the file before the patch (differs from `path` only for renames)."""
        return self.old_path or self.path


class PatchContext(_Frozen):
    """Everything a gate may look at: the files of one patch and, optionally, a reference patch."""

    files: list[FileChange]
    reference: PatchContext | None = None
    meta: dict[str, str] = {}
    _memo: dict[str, object] = PrivateAttr(default_factory=dict)

    def memo(self, key: str, compute: Callable[[], T]) -> T:
        """Compute a derived value once per context.

        Several gates share one expensive analysis (a single ruff run per patch); caching it here
        keeps gates independent of each other and of the order in which they run.
        """
        if key not in self._memo:
            self._memo[key] = compute()
        return cast(T, self._memo[key])


class Finding(_Frozen):
    gate: str
    severity: Severity
    message: str
    path: str | None = None
    line: int | None = None
    rule: str | None = None


class GateResult(_Frozen):
    gate: str
    status: GateStatus
    findings: list[Finding] = []
    metrics: dict[str, float] = {}


class Report(_Frozen):
    schema_version: Literal["1.0"] = "1.0"
    verdict: Verdict
    score: float = Field(ge=0, le=100)
    gates: list[GateResult]
    stats: dict[str, float] = {}
    meta: dict[str, str] = {}


class Penalty(_Frozen):
    """Score points a gate costs when it warns or fails."""

    warn: float = Field(default=0, ge=0)
    fail: float = Field(default=0, ge=0)


class Policy(_Frozen):
    """Every threshold the gates use, plus the score penalty of each gate.

    Policies are data, not code, so the study can rerun the whole corpus under a stricter or more
    lenient reading and show that its conclusions do not hinge on one set of thresholds.
    """

    name: str
    description: str = ""
    max_fuzz: int = Field(ge=0)
    flag_new_toplevel: bool
    ruff_target_version: str
    lint_correctness: list[str]
    lint_style: list[str]
    lint_style_ignore: list[str] = []
    security_rules: list[str]
    security_exempt_paths: dict[str, list[str]] = {}
    cc_abs: int = Field(ge=0)
    cc_ceiling: int = Field(ge=1)
    cc_reference_factor: float = Field(ge=0)
    max_files: int = Field(ge=1)
    churn_ratio: float = Field(gt=0)
    churn_min: int = Field(ge=0)
    churn_max: int = Field(ge=1)
    style_max_new: int = Field(ge=0)
    style_max_commented: int = Field(ge=0)
    style_max_todo: int = Field(ge=0)
    penalties: dict[str, Penalty]

    @classmethod
    def bundled(cls) -> list[str]:
        """Names of the policies shipped with the package."""
        return sorted(
            p.name.removesuffix(".toml") for p in _POLICIES.iterdir() if p.name.endswith(".toml")
        )

    @classmethod
    def load(cls, spec: str | Path = "default") -> Policy:
        """Load a bundled policy by name, or a policy file by path."""
        path = Path(spec)
        if path.suffix == ".toml" or path.is_file():
            return cls.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))
        if str(spec) not in cls.bundled():
            raise ValueError(
                f"unknown policy {spec!r}; bundled policies: {', '.join(cls.bundled())}"
            )
        return cls.model_validate(tomllib.loads((_POLICIES / f"{spec}.toml").read_text("utf-8")))

    def penalty(self, gate: str, status: GateStatus) -> float:
        """Points deducted for `gate` ending in `status`; passing and skipped gates cost nothing."""
        if status in ("pass", "skip"):
            return 0.0
        rule = self.penalties[gate]
        return rule.warn if status == "warn" else rule.fail
