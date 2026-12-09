/**
 * Invented Python bug-fix scenarios for explorer fixtures.
 *
 * Each template is a small module with a realistic bug, the "gold" fix a maintainer might
 * merge, an alternative correct fix, a plausible wrong fix (for unresolved patches) and a
 * larger rewrite of a neighbouring function (to exercise the churn gate). Placeholders are
 * written `@@name@@` so they never collide with Python braces or decorators.
 *
 * None of this code is taken from the real repositories; paths are plausible but invented.
 */

export const TEMPLATES = [
  {
    id: 'none-guard',
    title: '@@fn@@() raises AttributeError when the value is None',
    problem:
      "Calling @@fn@@(None) from a template raises AttributeError: 'NoneType' object has no attribute 'strftime'. Every other filter renders an empty string for a missing value, so a single null field breaks the whole page.",
    fn: '@@fn@@',
    debugVar: 'value',
    debugBefore: 'rendered = value.strftime(fmt)',
    complexVar: 'value',
    repro: '@@fn@@(None)',
    importName: '@@fn@@',
    pre: `"""Helpers for rendering @@noun@@ values."""
import datetime

from @@pkg@@.conf import settings
from @@pkg@@.utils.encoding import force_str

__all__ = ["@@fn@@", "format_range"]


def _localise(value, use_l10n=None):
    if use_l10n is None:
        use_l10n = settings.USE_L10N
    return force_str(value) if use_l10n else str(value)


def @@fn@@(value, fmt=None):
    """Return \`\`value\`\` rendered with \`\`fmt\`\` (defaults to the site format)."""
    fmt = fmt or settings.@@setting@@
    rendered = value.strftime(fmt)
    return _localise(rendered)


def format_range(start, end, fmt=None):
    """Render a range of two values separated by a dash."""
    if start == end:
        return @@fn@@(start, fmt)
    parts = []
    for item in (start, end):
        parts.append(@@fn@@(item, fmt))
    result = " - ".join(parts)
    return result


def is_naive(value):
    return isinstance(value, datetime.datetime) and value.tzinfo is None
`,
    gold: [
      [
        '    fmt = fmt or settings.',
        '    if value is None:\n        return ""\n    fmt = fmt or settings.',
      ],
    ],
    alt: [
      [
        '    fmt = fmt or settings.',
        '    if not value:\n        # Missing values render as an empty string, like other filters.\n        return ""\n    fmt = fmt or settings.',
      ],
    ],
    wrong: [
      [
        '    rendered = value.strftime(fmt)',
        '    rendered = value.strftime(fmt) if value else None',
      ],
    ],
    refactor: [
      `def format_range(start, end, fmt=None):
    """Render a range of two values separated by a dash."""
    if start == end:
        return @@fn@@(start, fmt)
    parts = []
    for item in (start, end):
        parts.append(@@fn@@(item, fmt))
    result = " - ".join(parts)
    return result`,
      `def format_range(start, end, fmt=None, separator=" - "):
    """Render a range of two values separated by \`\`separator\`\`.

    Both ends are rendered with the same format. When they render to the
    same text, only one is returned so that "1 May - 1 May" never appears.
    """
    formatted_start = @@fn@@(start, fmt)
    formatted_end = @@fn@@(end, fmt)
    if formatted_start == formatted_end:
        return formatted_start
    if not formatted_start or not formatted_end:
        return formatted_start or formatted_end
    return separator.join([formatted_start, formatted_end])`,
    ],
    test: `import datetime

from @@modpath@@ import @@fn@@


def test_@@fn@@_uses_format():
    value = datetime.date(2021, 3, 4)
    assert @@fn@@(value, "%Y") == "2021"
    assert @@fn@@(value, "%m") == "03"
`,
    testDrop: '    assert @@fn@@(value, "%m") == "03"',
    params: [
      {
        repo: 'django/django',
        path: 'django/utils/dateformat_helpers.py',
        pkg: 'django',
        fn: 'format_date',
        noun: 'date',
        setting: 'DATE_FORMAT',
      },
      {
        repo: 'sphinx-doc/sphinx',
        path: 'sphinx/util/datefmt.py',
        pkg: 'sphinx',
        fn: 'render_today',
        noun: 'date',
        setting: 'today_fmt',
      },
      {
        repo: 'astropy/astropy',
        path: 'astropy/time/formatting.py',
        pkg: 'astropy',
        fn: 'format_epoch',
        noun: 'epoch',
        setting: 'EPOCH_FORMAT',
      },
    ],
  },
  {
    id: 'truncate',
    title: '@@fn@@() returns one character more than the limit',
    problem:
      '@@fn@@(text, 10) can return an 11-character string: the ellipsis is counted one short. With a limit smaller than the ellipsis it slices from the end of the string instead of returning the ellipsis alone.',
    fn: '@@fn@@',
    debugVar: 'cut',
    debugBefore: 'return text[:cut]',
    complexVar: 'text',
    repro: '@@fn@@("abcdefghijklmnop", 10)',
    importName: '@@fn@@',
    pre: `import re
import unicodedata

ELLIPSIS = "..."
_space_re = re.compile(r"\\s+")


def normalise(text):
    """Collapse runs of whitespace and normalise to NFC."""
    text = unicodedata.normalize("NFC", text)
    return _space_re.sub(" ", text).strip()


def @@fn@@(text, limit, ellipsis=ELLIPSIS):
    """Truncate \`\`text\`\` to at most \`\`limit\`\` characters, ellipsis included."""
    text = normalise(text)
    if len(text) <= limit:
        return text
    cut = limit - len(ellipsis) + 1
    return text[:cut].rstrip() + ellipsis


def word_count(text):
    words = _space_re.split(normalise(text))
    count = 0
    for word in words:
        if word:
            count += 1
    return count
`,
    gold: [['    cut = limit - len(ellipsis) + 1', '    cut = max(limit - len(ellipsis), 0)']],
    alt: [
      [
        '    cut = limit - len(ellipsis) + 1\n    return text[:cut].rstrip() + ellipsis',
        '    if limit <= len(ellipsis):\n        return ellipsis[:limit]\n    cut = limit - len(ellipsis)\n    return text[:cut].rstrip() + ellipsis',
      ],
    ],
    wrong: [['    if len(text) <= limit:', '    if len(text) < limit:']],
    refactor: [
      `def word_count(text):
    words = _space_re.split(normalise(text))
    count = 0
    for word in words:
        if word:
            count += 1
    return count`,
      `def word_count(text, *, ignore_punctuation=False):
    """Count the words in \`\`text\`\`.

    Words are separated by any run of whitespace. With
    \`\`ignore_punctuation\`\`, tokens made only of punctuation are skipped.
    """
    normalised = normalise(text)
    if not normalised:
        return 0
    tokens = _space_re.split(normalised)
    if ignore_punctuation:
        tokens = [
            token
            for token in tokens
            if any(unicodedata.category(char)[0] != "P" for char in token)
        ]
    return len([token for token in tokens if token])`,
    ],
    test: `from @@modpath@@ import @@fn@@


def test_@@fn@@_keeps_short_text():
    assert @@fn@@("short", 10) == "short"
    assert len(@@fn@@("a" * 40, 10)) <= 11
`,
    testDrop: '    assert len(@@fn@@("a" * 40, 10)) <= 11',
    params: [
      { repo: 'django/django', path: 'django/utils/text_truncate.py', fn: 'truncate_chars' },
      { repo: 'sphinx-doc/sphinx', path: 'sphinx/util/shorten.py', fn: 'shorten' },
      { repo: 'pylint-dev/pylint', path: 'pylint/reporters/clip.py', fn: 'clip_message' },
    ],
  },
  {
    id: 'kwargs',
    title: '@@cls@@.@@fn@@() ignores per-call keyword arguments',
    problem:
      'Passing timeout=5 to @@cls@@.@@fn@@() has no effect: the keyword arguments are accepted but never forwarded, so every request uses the adapter-wide timeout.',
    fn: '@@fn@@',
    debugVar: 'attempt',
    debugBefore: 'attempt += 1',
    complexVar: 'request',
    repro: '@@cls@@(timeout=1).@@fn@@("https://example.invalid", timeout=5)',
    importName: '@@cls@@',
    pre: `from @@pkg@@.@@basemod@@ import @@base@@


class @@cls@@(@@base@@):
    """Retry a request a fixed number of times on connection errors."""

    def __init__(self, *, timeout=None, retries=3, **kwargs):
        super().__init__()
        self.timeout = timeout
        self.retries = retries
        self.options = kwargs

    def __repr__(self):
        return f"{type(self).__name__}(timeout={self.timeout!r}, retries={self.retries})"

    def @@fn@@(self, request, **kwargs):
        """Send \`\`request\`\` and return the response."""
        attempt = 0
        while True:
            try:
                return self._send(request)
            except ConnectionError:
                attempt += 1
                if attempt > self.retries:
                    raise

    def _send(self, request, **kwargs):
        kwargs.setdefault("timeout", self.timeout)
        return super().send(request, **kwargs)
`,
    gold: [
      [
        '                return self._send(request)',
        '                return self._send(request, **kwargs)',
      ],
    ],
    alt: [
      [
        '                return self._send(request)',
        '                return self._send(request, **{**self.options, **kwargs})',
      ],
    ],
    wrong: [
      [
        '                return self._send(request)',
        '                return self._send(request, timeout=self.timeout)',
      ],
    ],
    refactor: [
      `    def __repr__(self):
        return f"{type(self).__name__}(timeout={self.timeout!r}, retries={self.retries})"`,
      `    def __repr__(self):
        options = ", ".join(
            f"{key}={value!r}" for key, value in sorted(self.options.items())
        )
        parts = [
            f"timeout={self.timeout!r}",
            f"retries={self.retries}",
        ]
        if options:
            parts.append(options)
        return f"{type(self).__name__}({', '.join(parts)})"

    def __eq__(self, other):
        if not isinstance(other, type(self)):
            return NotImplemented
        return (self.timeout, self.retries) == (other.timeout, other.retries)`,
    ],
    test: `from @@modpath@@ import @@cls@@


def test_@@fn@@_repr():
    adapter = @@cls@@(timeout=3)
    assert "timeout=3" in repr(adapter)
    assert adapter.retries == 3
`,
    testDrop: '    assert adapter.retries == 3',
    params: [
      {
        repo: 'psf/requests',
        path: 'requests/retrying.py',
        pkg: 'requests',
        basemod: 'adapters',
        base: 'HTTPAdapter',
        cls: 'RetryingAdapter',
        fn: 'send_with_retry',
      },
      {
        repo: 'sphinx-doc/sphinx',
        path: 'sphinx/util/http_retry.py',
        pkg: 'sphinx',
        basemod: 'util.requests',
        base: 'Session',
        cls: 'RetrySession',
        fn: 'fetch',
      },
    ],
  },
  {
    id: 'escape',
    title: 'Patterns containing regex metacharacters match the wrong names',
    problem:
      'A pattern such as "test_a.b*" is meant to be a glob, but it is turned into a regular expression without escaping, so "." matches any character and names like "test_aXb_1" are selected. Patterns with "+" or "(" raise re.error.',
    fn: '@@fn@@',
    debugVar: 'parts',
    debugBefore: 'self._compiled = re.compile',
    complexVar: 'self.patterns',
    repro: '@@cls@@(["test_a.b*"]).matches("test_aXb_1")',
    importName: '@@cls@@',
    pre: `import re


class @@cls@@:
    """Match names against a list of glob-like patterns."""

    def __init__(self, patterns, ignore_case=False):
        self.patterns = list(patterns)
        self.flags = re.IGNORECASE if ignore_case else 0
        self._compiled = None

    def @@fn@@(self):
        if self._compiled is None:
            parts = [p.replace("*", ".*") for p in self.patterns]
            self._compiled = re.compile("|".join(parts), self.flags)
        return self._compiled

    def matches(self, name):
        return bool(self.@@fn@@().fullmatch(name))

    def filter(self, names):
        result = []
        for name in names:
            if self.matches(name):
                result.append(name)
        return result
`,
    gold: [
      [
        '            parts = [p.replace("*", ".*") for p in self.patterns]',
        '            parts = [re.escape(p).replace(r"\\*", ".*") for p in self.patterns]',
      ],
    ],
    alt: [
      [
        '            parts = [p.replace("*", ".*") for p in self.patterns]',
        '            parts = [".*".join(map(re.escape, p.split("*"))) for p in self.patterns]',
      ],
    ],
    wrong: [
      [
        '            parts = [p.replace("*", ".*") for p in self.patterns]',
        '            parts = [p.replace(".", r"\\.").replace("*", ".*") for p in self.patterns]',
      ],
    ],
    refactor: [
      `    def filter(self, names):
        result = []
        for name in names:
            if self.matches(name):
                result.append(name)
        return result`,
      `    def filter(self, names, *, invert=False):
        """Return the names that match (or, with \`\`invert\`\`, do not match).

        The order of \`\`names\`\` is preserved and duplicates are kept.
        """
        selected = []
        rejected = []
        for name in names:
            if self.matches(name):
                selected.append(name)
            else:
                rejected.append(name)
        return rejected if invert else selected`,
    ],
    test: `from @@modpath@@ import @@cls@@


def test_star_matches_anything():
    matcher = @@cls@@(["test_*"])
    assert matcher.matches("test_one")
    assert not matcher.matches("one_test")
`,
    testDrop: '    assert not matcher.matches("one_test")',
    params: [
      {
        repo: 'pytest-dev/pytest',
        path: 'src/_pytest/name_filter.py',
        cls: 'NameFilter',
        fn: 'compiled',
      },
      {
        repo: 'pylint-dev/pylint',
        path: 'pylint/utils/ignore_globs.py',
        cls: 'IgnoreList',
        fn: '_pattern',
      },
      {
        repo: 'sphinx-doc/sphinx',
        path: 'sphinx/util/name_matching.py',
        cls: 'NameMatcher',
        fn: 'regex',
      },
    ],
  },
  {
    id: 'float-compare',
    title: '@@fn@@() rejects evenly spaced floats because of rounding error',
    problem:
      '@@fn@@([0.1, 0.2, 0.3], 0.1) returns False. The differences are compared with == against the step, so ordinary floating-point rounding makes regular grids look irregular.',
    fn: '@@fn@@',
    debugVar: 'arr',
    debugBefore: 'diffs = np.diff(arr)',
    complexVar: 'values',
    repro: '@@fn@@([0.1, 0.2, 0.3], 0.1)',
    importName: '@@fn@@',
    pre: `import math

import numpy as np


def _as_array(values):
    arr = np.asarray(values, dtype=float)
    if arr.ndim != 1:
        raise ValueError("expected a one-dimensional sequence")
    return arr


def @@fn@@(values, step):
    """Return True when \`\`values\`\` are evenly spaced by \`\`step\`\`."""
    arr = _as_array(values)
    if arr.size < 2:
        return True
    diffs = np.diff(arr)
    return bool(np.all(diffs == step))


def spacing(values):
    arr = _as_array(values)
    if arr.size < 2:
        return math.nan
    return float(np.median(np.diff(arr)))
`,
    gold: [
      [
        '    return bool(np.all(diffs == step))',
        '    return bool(np.allclose(diffs, step, rtol=1e-9, atol=0))',
      ],
    ],
    alt: [
      [
        '    return bool(np.all(diffs == step))',
        '    return all(math.isclose(d, step, rel_tol=1e-9) for d in diffs)',
      ],
    ],
    wrong: [
      [
        '    return bool(np.all(diffs == step))',
        '    return bool(np.all(np.round(diffs, 6) == step))',
      ],
    ],
    refactor: [
      `def spacing(values):
    arr = _as_array(values)
    if arr.size < 2:
        return math.nan
    return float(np.median(np.diff(arr)))`,
      `def spacing(values, *, robust=True):
    """Return the typical spacing between consecutive values.

    With \`\`robust\`\` (the default) the median difference is used, which
    ignores a few outliers; otherwise the mean difference is returned.
    Sequences shorter than two elements have no spacing and give NaN.
    """
    arr = _as_array(values)
    if arr.size < 2:
        return math.nan
    diffs = np.diff(arr)
    if robust:
        return float(np.median(diffs))
    return float(np.mean(diffs))`,
    ],
    test: `from @@modpath@@ import @@fn@@


def test_@@fn@@_integers():
    assert @@fn@@([1, 2, 3], 1)
    assert not @@fn@@([1, 2, 4], 1)
`,
    testDrop: '    assert not @@fn@@([1, 2, 4], 1)',
    params: [
      {
        repo: 'matplotlib/matplotlib',
        path: 'lib/matplotlib/tick_spacing.py',
        fn: 'is_evenly_spaced',
      },
      { repo: 'pydata/xarray', path: 'xarray/core/regular_index.py', fn: 'is_regular' },
      {
        repo: 'scikit-learn/scikit-learn',
        path: 'sklearn/utils/_uniform_grid.py',
        fn: 'check_uniform_grid',
      },
      { repo: 'mwaskom/seaborn', path: 'seaborn/_core/step_check.py', fn: 'has_uniform_step' },
    ],
  },
  {
    id: 'sort-none',
    title: 'Ordering fails with TypeError when some @@key@@ values are None',
    problem:
      "@@cls@@.@@fn@@() raises TypeError: '<' not supported between instances of 'NoneType' and 'int' as soon as one item has no @@key@@. Items without a value should sort last.",
    fn: '@@fn@@',
    debugVar: 'key',
    debugBefore: 'getter = attrgetter(key)',
    complexVar: 'key',
    repro: '@@cls@@([]).@@fn@@()',
    importName: '@@cls@@',
    pre: `from operator import attrgetter


class @@cls@@:
    def __init__(self, items=None):
        self._items = list(items or [])

    def __len__(self):
        return len(self._items)

    def add(self, item):
        self._items.append(item)
        return item

    def @@fn@@(self, key="@@key@@", reverse=False):
        """Return the items ordered by \`\`key\`\`."""
        getter = attrgetter(key)
        return sorted(self._items, key=getter, reverse=reverse)

    def first(self):
        ordered = self.@@fn@@()
        if not ordered:
            return None
        return ordered[0]
`,
    gold: [
      [
        '        return sorted(self._items, key=getter, reverse=reverse)',
        '\n        def sort_key(item):\n            value = getter(item)\n            return (value is None, value)\n\n        return sorted(self._items, key=sort_key, reverse=reverse)',
      ],
    ],
    alt: [
      [
        '        return sorted(self._items, key=getter, reverse=reverse)',
        '        present = [item for item in self._items if getter(item) is not None]\n        missing = [item for item in self._items if getter(item) is None]\n        return sorted(present, key=getter, reverse=reverse) + missing',
      ],
    ],
    wrong: [
      [
        '        return sorted(self._items, key=getter, reverse=reverse)',
        '        items = [item for item in self._items if getter(item) is not None]\n        return sorted(items, key=getter, reverse=reverse)',
      ],
    ],
    refactor: [
      `    def first(self):
        ordered = self.@@fn@@()
        if not ordered:
            return None
        return ordered[0]`,
      `    def first(self, key="@@key@@"):
        """Return the first item by \`\`key\`\`, or None if empty."""
        ordered = self.@@fn@@(key=key)
        return ordered[0] if ordered else None

    def last(self, key="@@key@@"):
        """Return the last item by \`\`key\`\`, or None if empty."""
        ordered = self.@@fn@@(key=key)
        return ordered[-1] if ordered else None

    def __iter__(self):
        return iter(self._items)`,
    ],
    test: `from types import SimpleNamespace

from @@modpath@@ import @@cls@@


def test_@@fn@@_orders_by_key():
    items = @@cls@@([SimpleNamespace(@@key@@=2), SimpleNamespace(@@key@@=1)])
    assert [i.@@key@@ for i in items.@@fn@@()] == [1, 2]
    assert len(items) == 2
`,
    testDrop: '    assert len(items) == 2',
    params: [
      {
        repo: 'django/django',
        path: 'django/contrib/admin/ordering_helpers.py',
        cls: 'ChangeListItems',
        fn: 'ordered',
        key: 'modified',
      },
      {
        repo: 'sympy/sympy',
        path: 'sympy/utilities/term_order.py',
        cls: 'TermCollection',
        fn: 'sorted_terms',
        key: 'degree',
      },
      {
        repo: 'pylint-dev/pylint',
        path: 'pylint/message/queue.py',
        cls: 'MessageQueue',
        fn: 'sorted_messages',
        key: 'line',
      },
    ],
  },
  {
    id: 'broad-except',
    title: 'Errors raised inside a backend are reported as "not available"',
    problem:
      '@@fn@@() catches every exception while importing a backend. A backend that is installed but has a bug (an ImportError of one of its own dependencies, a NameError at import time) is silently skipped, and users see "backend not available" instead of the real traceback.',
    fn: '@@fn@@',
    debugVar: 'name',
    debugBefore: 'if name in _cache:',
    complexVar: 'name',
    repro: '@@fn@@("broken")',
    importName: '@@fn@@',
    pre: `import importlib
import logging

logger = logging.getLogger(__name__)

_cache = {}


def @@fn@@(name):
    """Import and return the backend called \`\`name\`\`, or None if it is missing."""
    if name in _cache:
        return _cache[name]
    try:
        module = importlib.import_module(f"@@pkg@@.backends.{name}")
    except Exception:
        logger.debug("backend %s not available", name)
        return None
    _cache[name] = module
    return module


def available(names):
    found = []
    for name in names:
        if @@fn@@(name) is not None:
            found.append(name)
    return found
`,
    gold: [
      [
        '    except Exception:\n',
        '    except ModuleNotFoundError as exc:\n        if exc.name != f"@@pkg@@.backends.{name}":\n            raise\n',
      ],
    ],
    alt: [
      [
        '    except Exception:\n',
        '    except ImportError as exc:\n        if getattr(exc, "name", None) != f"@@pkg@@.backends.{name}":\n            raise\n',
      ],
    ],
    wrong: [['    except Exception:\n', '    except (ImportError, AttributeError):\n']],
    refactor: [
      `def available(names):
    found = []
    for name in names:
        if @@fn@@(name) is not None:
            found.append(name)
    return found`,
      `def available(names=None):
    """Return the names of the backends that can be imported.

    With no argument, every module in the backends package is tried.
    """
    if names is None:
        package = importlib.import_module("@@pkg@@.backends")
        names = sorted(
            entry.name
            for entry in importlib.resources.files(package).iterdir()
            if entry.name.endswith(".py") and not entry.name.startswith("_")
        )
        names = [name[:-3] for name in names]
    return [name for name in names if @@fn@@(name) is not None]`,
    ],
    test: `from @@modpath@@ import @@fn@@, available


def test_missing_backend_is_none():
    assert @@fn@@("does_not_exist") is None
    assert available(["does_not_exist"]) == []
`,
    testDrop: '    assert available(["does_not_exist"]) == []',
    params: [
      {
        repo: 'matplotlib/matplotlib',
        path: 'lib/matplotlib/backend_lookup.py',
        pkg: 'matplotlib',
        fn: 'load_backend',
      },
      {
        repo: 'pydata/xarray',
        path: 'xarray/backends/discovery.py',
        pkg: 'xarray',
        fn: 'get_backend',
      },
      {
        repo: 'astropy/astropy',
        path: 'astropy/io/reader_lookup.py',
        pkg: 'astropy.io',
        fn: 'load_reader',
      },
      {
        repo: 'pallets/flask',
        path: 'src/flask/plugin_lookup.py',
        pkg: 'flask',
        fn: 'load_plugin',
      },
    ],
  },
  {
    id: 'mutable-default',
    title: 'Options leak between @@cls@@ instances',
    problem:
      'Changing an option on one @@cls@@ changes it on every other instance. The constructor uses a mutable default argument and @@fn@@() makes a shallow copy, so all instances share one options dict.',
    fn: '@@fn@@',
    debugVar: 'overrides',
    debugBefore: 'clone = copy.',
    complexVar: 'overrides',
    repro: '@@cls@@("a").@@fn@@(verbose=True).options is @@cls@@("b").options',
    importName: '@@cls@@',
    pre: `import copy


class @@cls@@:
    """A named bundle of options."""

    defaults = {"@@opt@@": True, "verbose": False}

    def __init__(self, name, options={}):
        self.name = name
        self.options = options
        self.options.update(self.defaults)

    def @@fn@@(self, **overrides):
        """Return a copy of this object with \`\`overrides\`\` applied."""
        clone = copy.copy(self)
        clone.options.update(overrides)
        return clone

    def get(self, key, default=None):
        return self.options.get(key, default)
`,
    gold: [
      [
        '    def __init__(self, name, options={}):\n        self.name = name\n        self.options = options\n        self.options.update(self.defaults)',
        '    def __init__(self, name, options=None):\n        self.name = name\n        self.options = {**self.defaults, **(options or {})}',
      ],
      [
        '        clone.options.update(overrides)',
        '        clone.options = {**self.options, **overrides}',
      ],
    ],
    alt: [
      [
        '        self.options = options\n        self.options.update(self.defaults)',
        '        self.options = dict(self.defaults)\n        self.options.update(options)',
      ],
      ['        clone = copy.copy(self)', '        clone = copy.deepcopy(self)'],
    ],
    wrong: [['        clone = copy.copy(self)', '        clone = copy.deepcopy(self)']],
    refactor: [
      `    def get(self, key, default=None):
        return self.options.get(key, default)`,
      `    def get(self, key, default=None):
        """Return the option \`\`key\`\`, or \`\`default\`\` if it is not set."""
        try:
            return self.options[key]
        except KeyError:
            return default

    def __eq__(self, other):
        if not isinstance(other, @@cls@@):
            return NotImplemented
        return self.name == other.name and self.options == other.options

    def __repr__(self):
        return f"@@cls@@({self.name!r}, {self.options!r})"`,
    ],
    test: `from @@modpath@@ import @@cls@@


def test_defaults_applied():
    settings = @@cls@@("x")
    assert settings.get("@@opt@@") is True
    assert settings.get("verbose") is False
`,
    testDrop: '    assert settings.get("verbose") is False',
    params: [
      {
        repo: 'sympy/sympy',
        path: 'sympy/printing/printer_options.py',
        cls: 'PrinterOptions',
        opt: 'order',
        fn: 'with_options',
      },
      {
        repo: 'scikit-learn/scikit-learn',
        path: 'sklearn/utils/_config_bundle.py',
        cls: 'ConfigBundle',
        opt: 'assume_finite',
        fn: 'replace',
      },
      {
        repo: 'pytest-dev/pytest',
        path: 'src/_pytest/report_options.py',
        cls: 'ReportOptions',
        opt: 'color',
        fn: 'evolve',
      },
    ],
  },
];

export const COMPAT_PRE = `"""Small compatibility helpers shared by the package."""
import sys

PY311 = sys.version_info >= (3, 11)


def ensure_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]
`;

export const COMPAT_ADDITION = `

def is_missing(value):
    """Return True for None and empty strings."""
    return value is None or value == ""
`;
