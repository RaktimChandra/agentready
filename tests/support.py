"""Helpers shared by the test modules."""

import subprocess
from collections.abc import Callable
from pathlib import Path

GitRepo = Callable[[dict[str, str]], Path]


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return result.stdout.strip()
