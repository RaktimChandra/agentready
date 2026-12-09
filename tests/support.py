"""Helpers shared by the test modules."""

import subprocess
from collections.abc import Callable
from pathlib import Path

from agentready.context import build_context
from agentready.gates import GATES
from agentready.models import GateResult, PatchContext, Policy
from agentready.providers import DirectoryProvider, PreImageProvider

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


def run_gate(
    gate_id: str, case: str, reference: str | None = None, policy: str = "default"
) -> GateResult:
    """Evaluate one gate on a fixture diff."""
    gate = next(gate for gate in GATES if gate.id == gate_id)
    return gate.evaluate(context(case, reference), Policy.load(policy))


class MemoryProvider(PreImageProvider):
    """Pre-images held in a dict, for tests that need content the fixture project lacks."""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files

    def read(self, path: str, blob: str | None = None) -> bytes | None:
        return self.files.get(path)


AUDIT = FIXTURES / "audit"


def audit_context(name: str) -> PatchContext:
    """Context for a real case from the gate audit: the patch and its pre-images, as extracted
    from the upstream repository (plus the reference patch and its own base, when stored)."""
    case = AUDIT / name
    reference = case / "reference.diff"
    return build_context(
        (case / "patch.diff").read_text(),
        DirectoryProvider(case / "pre"),
        reference.read_text() if reference.exists() else None,
        reference_provider=DirectoryProvider(case / "reference_pre")
        if reference.exists()
        else None,
        meta={"case": name},
    )
