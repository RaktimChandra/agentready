from pathlib import Path

import pytest

from tests.support import GitRepo, git


@pytest.fixture
def make_repo(tmp_path: Path) -> GitRepo:
    """Create a git work tree with one commit holding `files`."""

    def create(files: dict[str, str]) -> Path:
        repo = tmp_path / "repo"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        git(repo, "config", "user.email", "test@example.com")
        git(repo, "config", "user.name", "Test")
        for name, content in files.items():
            path = repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "base")
        return repo

    return create


# The fixture project contains its own tests/ directory; it is patch input, not part of our suite.
collect_ignore = ["fixtures"]
