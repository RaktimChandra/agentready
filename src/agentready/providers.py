"""Pre-image providers: where the content of a file *before* the patch comes from.

Providers return raw bytes (decoding is the context builder's job, which also decides what counts
as binary) and `None` when the path does not exist. Infrastructure failures, such as a missing
repository or an unknown revision, raise `ProviderError` instead: they are not facts about the
patch and must not be scored as if they were.
"""

from __future__ import annotations

import subprocess
import weakref
from abc import ABC, abstractmethod
from pathlib import Path
from types import TracebackType
from typing import IO, Self


class ProviderError(RuntimeError):
    """The provider itself is unusable (bad repository, revision or git installation)."""


class PreImageProvider(ABC):
    """Returns file contents as they were before a patch."""

    @abstractmethod
    def read(self, path: str, blob: str | None = None) -> bytes | None:
        """Content of repo-relative `path`, or `None` if absent.

        `blob` is the abbreviated pre-image hash from the diff's `index` line, when there is one;
        providers that cannot use it ignore it.
        """

    def has_directory(self, path: str) -> bool | None:
        """Whether directory `path` exists in the pre-image tree; `None` when unknown."""
        return None

    def close(self) -> None:  # noqa: B027 - providers without resources need no cleanup
        """Release any processes or handles the provider holds."""

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()


class DirectoryProvider(PreImageProvider):
    """Reads pre-images from a working tree on disk (the CLI default)."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ProviderError(f"not a directory: {self.root}")

    def read(self, path: str, blob: str | None = None) -> bytes | None:
        target = (self.root / path).resolve()
        if not target.is_relative_to(self.root) or not target.is_file():
            return None
        return target.read_bytes()

    def has_directory(self, path: str) -> bool | None:
        target = (self.root / path).resolve()
        return target.is_relative_to(self.root) and target.is_dir()


class _CatFile:
    """A long-lived `git cat-file --batch` process.

    Spawning `git show` per file costs a few milliseconds; the study reads hundreds of thousands of
    pre-images, so one process per repository answers every query over a pipe instead.
    """

    def __init__(self, repo: Path) -> None:
        try:
            self._process = subprocess.Popen(
                ["git", "-C", str(repo), "cat-file", "--batch"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            raise ProviderError(f"cannot run git: {exc}") from exc
        self._finalizer = weakref.finalize(self, _stop, self._process)

    def get(self, name: str) -> bytes | None:
        """The blob called `name` (any git object expression), or `None` if it is not a blob."""
        found = self.lookup(name)
        return found[1] if found and found[0] == b"blob" else None

    def lookup(self, name: str) -> tuple[bytes, bytes] | None:
        """(type, content) of the object called `name`, or `None` if it does not exist."""
        if "\n" in name:
            return None
        stdin, stdout = self._pipes()
        stdin.write(name.encode("utf-8", "surrogateescape") + b"\n")
        stdin.flush()
        line = stdout.readline()
        if not line:
            raise ProviderError("git cat-file exited unexpectedly")
        # "<name> missing" echoes the name, which may contain spaces; a hit is always
        # "<sha> <type> <size>".
        header = line.split()
        if (
            line.rstrip().endswith((b" missing", b" ambiguous"))
            or len(header) != 3
            or not header[2].isdigit()
        ):
            return None
        content = stdout.read(int(header[2]) + 1)[:-1]
        return header[1], content

    def _pipes(self) -> tuple[IO[bytes], IO[bytes]]:
        if self._process.stdin is None or self._process.stdout is None:
            raise ProviderError("git cat-file pipes are closed")
        return self._process.stdin, self._process.stdout

    def close(self) -> None:
        self._finalizer()


def _stop(process: subprocess.Popen[bytes]) -> None:
    if process.stdin:
        process.stdin.close()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
    if process.stdout:
        process.stdout.close()


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, text=True, check=False
        )
    except OSError as exc:
        raise ProviderError(f"cannot run git: {exc}") from exc


def _check_repository(repo: Path) -> None:
    if _git(repo, "rev-parse", "--git-dir").returncode != 0:
        raise ProviderError(f"not a git repository: {repo}")


def _resolve_commit(repo: Path, rev: str) -> str:
    _check_repository(repo)
    result = _git(repo, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    if result.returncode != 0:
        raise ProviderError(f"{rev!r} is not a commit in {repo}")
    return result.stdout.strip()


class GitTreeProvider(PreImageProvider):
    """Reads pre-images from a commit of a git repository; works on bare repositories too.

    `rev` is resolved to a commit hash once, so a moving branch cannot change answers mid-run.
    """

    def __init__(self, repo: str | Path, rev: str = "HEAD") -> None:
        self.repo = Path(repo)
        self.commit = _resolve_commit(self.repo, rev)
        self._cat = _CatFile(self.repo)

    def read(self, path: str, blob: str | None = None) -> bytes | None:
        return self._cat.get(f"{self.commit}:{path}")

    def has_directory(self, path: str) -> bool | None:
        found = self._cat.lookup(f"{self.commit}:{path}")
        return found is not None and found[0] == b"tree"

    def close(self) -> None:
        self._cat.close()


class BlobProvider(PreImageProvider):
    """Reads the exact pre-image blob named in the diff's `index` line.

    An agent's base commit can differ slightly from the one we reconstruct; the blob hash pins the
    content the patch was actually generated against. Paths without a usable hash (added files,
    diffs without `index` lines, blobs the repository lacks) go to `fallback`.
    """

    def __init__(self, repo: str | Path, fallback: PreImageProvider | None = None) -> None:
        self.repo = Path(repo)
        self.fallback = fallback
        _check_repository(self.repo)
        self._cat = _CatFile(self.repo)

    def read(self, path: str, blob: str | None = None) -> bytes | None:
        if blob:
            content = self._cat.get(f"{blob}^{{blob}}")
            if content is not None:
                return content
        return self.fallback.read(path) if self.fallback else None

    def has_directory(self, path: str) -> bool | None:
        return self.fallback.has_directory(path) if self.fallback else None

    def close(self) -> None:
        self._cat.close()
        if self.fallback:
            self.fallback.close()
