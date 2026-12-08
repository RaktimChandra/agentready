"""Helpers shared by the test modules."""

import subprocess
from collections.abc import Callable
from pathlib import Path

from agentready.context import build_context
from agentready.models import PatchContext
from agentready.providers import DirectoryProvider

FIXTURES = Path(__file__).parent / "fixtures"
PROJECT = FIXTURES / "project"
GATE_DIFFS = FIXTURES / "gates"

GitRepo = Callable[[dict[str, str]], Path]


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def gate_diff(name: str) -> str:
    return (GATE_DIFFS / f"{name}.diff").read_text()


def project_files() -> dict[str, str]:
    return {
        str(path.relative_to(PROJECT)): path.read_text()
        for path in sorted(PROJECT.rglob("*"))
        if path.is_file()
    }


def context(name: str, reference: str | None = None) -> PatchContext:
    """Context for fixture diff `name` against the fixture project, optionally with a reference."""
    return build_context(
        gate_diff(name),
        DirectoryProvider(PROJECT),
        gate_diff(reference) if reference else None,
        meta={"case": name},
    )
