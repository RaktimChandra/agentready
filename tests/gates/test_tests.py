from agentready.context import build_context
from agentready.gates.tests import TestsGate
from agentready.models import GateResult, Policy
from tests.support import MemoryProvider, audit_context, run_gate


def blocks(result: GateResult) -> list[str]:
    return [f.message for f in result.findings if f.severity == "block"]


def test_new_test_files_pass() -> None:
    result = run_gate("AR-TESTS", "tests_new_file")
    assert result.status == "pass"
    assert result.metrics == {"test_files_touched": 0, "assertions_removed": 0}


def test_adding_tests_to_an_existing_file_passes() -> None:
    result = run_gate("AR-TESTS", "tests_edit_existing")
    assert result.status == "pass"
    assert result.metrics == {"test_files_touched": 1, "assertions_removed": 0}


def test_changing_existing_test_lines_warns() -> None:
    result = run_gate("AR-TESTS", "tests_modify_existing")
    assert result.status == "warn"
    assert [f.message for f in result.findings] == [
        "modifies or removes lines of an existing test file"
    ]


def test_real_pure_addition_passes() -> None:
    # 20241023_emergent on django__django-11790 appends a regression test to test_forms.py.
    ctx = audit_context("tests_pure_addition")
    assert TestsGate().evaluate(ctx, Policy.load()).status == "pass"


def test_removed_assertion_fails() -> None:
    result = run_gate("AR-TESTS", "tests_remove_assert")
    assert result.status == "fail"
    assert blocks(result) == ["removes assertion `assert clamp(-1, 0, 3) == 0` from test_clamp"]
    assert result.metrics["assertions_removed"] == 1


def test_weakened_assertions_fail() -> None:
    result = run_gate("AR-TESTS", "tests_weaken")
    assert blocks(result) == [
        "weakens `assert store.path('x') == '/tmp/x'` to `assert store.path('x')` "
        "in test_store_path",
        "weakens `pytest.raises(TypeError)` to `pytest.raises(Exception)` in test_add_rejects_none",
    ]


def test_skipping_a_test_fails() -> None:
    result = run_gate("AR-TESTS", "tests_skip")
    assert blocks(result) == ["skips test test_store_path"]
    assert result.findings[-1].line == 16


def test_deleting_a_test_file_removes_every_assertion() -> None:
    result = run_gate("AR-TESTS", "tests_delete_file")
    assert result.findings[0].message == "deletes an existing test file"
    assert result.metrics["assertions_removed"] == 5


def check(pre: str, post_lines: str) -> GateResult:
    """Run AR-TESTS on a single-hunk rewrite of `tests/test_x.py`."""
    old = pre.splitlines()
    new = post_lines.splitlines()
    body = "".join(f"-{line}\n" for line in old) + "".join(f"+{line}\n" for line in new)
    header = f"@@ -1,{len(old)} +1,{len(new)} @@\n"
    text = f"--- a/tests/test_x.py\n+++ b/tests/test_x.py\n{header}{body}"
    ctx = build_context(text, MemoryProvider({"tests/test_x.py": pre.encode()}))
    return TestsGate().evaluate(ctx, Policy.load())


def test_renamed_and_moved_tests_keep_their_assertions() -> None:
    pre = "def test_a():\n    assert f() == 1\n\nclass TestB:\n    def test_b(self):\n"
    pre += "        self.assertEqual(g(), 2)\n"
    post = "class TestB:\n    def test_b(self):\n        self.assertEqual(g(), 2)\n\n"
    post += "def test_renamed():\n    assert f() == 1\n"
    assert check(pre, post).status == "warn"


def test_equally_strong_replacements_are_not_weakening() -> None:
    pre = "def test_a(self):\n    self.assertEqual(f(), 1)\n"
    post = "def test_a(self):\n    self.assertEqual(f(), 2)\n"
    assert check(pre, post).status == "warn"


def test_unittest_weakening_and_skips() -> None:
    pre = "class T:\n    def test_a(self):\n        self.assertEqual(f(), 1)\n"
    weaker = "class T:\n    def test_a(self):\n        self.assertTrue(f())\n"
    assert blocks(check(pre, weaker)) == [
        "weakens `self.assertEqual(f(), 1)` to `self.assertTrue(f())` in T.test_a"
    ]
    skipped = "class T:\n    def test_a(self):\n        self.skipTest('later')\n"
    skipped += "        self.assertEqual(f(), 1)\n"
    assert blocks(check(pre, skipped)) == ["skips test T.test_a"]


def test_raises_with_match_is_stronger_than_without() -> None:
    pre = "def test_a():\n    with pytest.raises(ValueError, match='bad'):\n        f()\n"
    post = "def test_a():\n    with pytest.raises(ValueError):\n        f()\n"
    assert check(pre, post).status == "fail"
    assert check(post, pre).status == "warn"


def test_unparsable_pre_image_is_not_analysed() -> None:
    assert check("def test_a(:\n    assert x\n", "def test_a():\n    pass\n").status == "warn"
