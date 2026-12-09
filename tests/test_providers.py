from pathlib import Path

import pytest

from agentready.providers import BlobProvider, DirectoryProvider, GitTreeProvider, ProviderError
from tests.support import GitRepo, git


def test_directory_provider_reads_files_and_refuses_escapes(tmp_path: Path) -> None:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text("x = 1\n")
    provider = DirectoryProvider(tmp_path)
    assert provider.read("pkg/a.py") == b"x = 1\n"
    assert provider.read("pkg/missing.py") is None
    assert provider.read("pkg") is None
    assert provider.read("../outside.py") is None


def test_directory_provider_requires_a_directory(tmp_path: Path) -> None:
    with pytest.raises(ProviderError):
        DirectoryProvider(tmp_path / "nope")


def test_git_tree_provider_reads_a_revision(make_repo: GitRepo) -> None:
    repo = make_repo({"a.py": "old\n", "pkg/b.py": "b\n"})
    (repo / "a.py").write_text("new\n")
    git(repo, "commit", "-qam", "change")
    with GitTreeProvider(repo, "HEAD~1") as provider:
        assert provider.read("a.py") == b"old\n"
        assert provider.read("pkg/b.py") == b"b\n"
        assert provider.read("pkg") is None
        assert provider.read("missing.py") is None
        assert provider.read("bad\nname") is None


def test_git_tree_provider_works_on_bare_repositories(make_repo: GitRepo, tmp_path: Path) -> None:
    repo = make_repo({"a.py": "content\n"})
    bare = tmp_path / "bare.git"
    git(tmp_path, "clone", "-q", "--bare", str(repo), str(bare))
    with GitTreeProvider(bare, "main") as provider:
        assert provider.read("a.py") == b"content\n"


def test_git_tree_provider_rejects_bad_inputs(make_repo: GitRepo, tmp_path: Path) -> None:
    repo = make_repo({"a.py": ""})
    with pytest.raises(ProviderError, match="not a commit"):
        GitTreeProvider(repo, "no-such-branch")
    with pytest.raises(ProviderError, match="not a git repository"):
        GitTreeProvider(tmp_path / "missing")


def test_blob_provider_prefers_the_index_hash(make_repo: GitRepo) -> None:
    repo = make_repo({"a.py": "base version\n"})
    blob = git(repo, "rev-parse", "HEAD:a.py")[:10]
    (repo / "a.py").write_text("later version\n")
    git(repo, "commit", "-qam", "later")
    with BlobProvider(repo, GitTreeProvider(repo, "HEAD")) as provider:
        assert provider.read("a.py", blob) == b"base version\n"
        assert provider.read("a.py") == b"later version\n"
        assert provider.read("a.py", "0123456789") == b"later version\n"
    with BlobProvider(repo) as provider:
        assert provider.read("a.py") is None


def test_git_tree_provider_handles_missing_names_with_spaces(make_repo: GitRepo) -> None:
    """`git cat-file` echoes a missing name back; a space in it must not break parsing."""
    repo = make_repo({"a.py": "x = 1\n", "dir with space/b.py": "b\n"})
    with GitTreeProvider(repo, "HEAD") as provider:
        assert provider.read("no such file.py") is None
        assert provider.read("dir with space/b.py") == b"b\n"
        assert provider.read("a.py") == b"x = 1\n"


def test_providers_know_which_directories_exist(make_repo: GitRepo, tmp_path: Path) -> None:
    repo = make_repo({"pkg/a.py": "x\n", "top.py": "y\n"})
    with GitTreeProvider(repo, "HEAD") as tree:
        assert tree.has_directory("pkg") is True
        assert tree.has_directory("top.py") is False
        assert tree.has_directory("missing") is False
    with BlobProvider(repo, GitTreeProvider(repo, "HEAD")) as blobs:
        assert blobs.has_directory("pkg") is True
    with BlobProvider(repo) as blobs:
        assert blobs.has_directory("pkg") is None
    assert DirectoryProvider(repo).has_directory("pkg") is True
    assert DirectoryProvider(repo).has_directory("../") is False
