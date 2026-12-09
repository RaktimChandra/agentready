"""Cached, quiet parsing of Python source shared by the AST-based gates."""

from __future__ import annotations

import ast
import warnings
from functools import lru_cache


@lru_cache(maxsize=256)
def parse_module(source: str) -> ast.Module | None:
    """The module's AST, or `None` if it does not parse.

    Several gates parse the same pre- and post-images; caching makes that one parse each. Parser
    warnings (invalid escape sequences in old code) are silenced: they are not findings, and the
    study would otherwise print thousands of them.
    """
    try:
        return _parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def syntax_error(source: str) -> SyntaxError | None:
    """The error that stops `source` from parsing, if any."""
    try:
        _parse(source)
    except SyntaxError as exc:
        return exc
    except (ValueError, RecursionError, MemoryError) as exc:
        return SyntaxError(f"{type(exc).__name__}: {exc}")
    return None


def _parse(source: str) -> ast.Module:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return ast.parse(source)
