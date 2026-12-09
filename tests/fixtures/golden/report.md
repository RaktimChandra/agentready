**AgentReady: BLOCK** · score 0/100 · 4 files, +7 -4 · policy `default`

| Gate | Check | Result | Findings |
|---|---|---|---|
| AR-APPLY | Patch applies | pass |  |
| AR-SYNTAX | Python parses | pass |  |
| AR-SCRATCH | No scratch files | **fail** | 1 |
| AR-TESTS | Tests kept intact | **fail** | 3 |
| AR-DEBUG | No debug leftovers | pass |  |
| AR-LINT | No new lint errors | pass |  |
| AR-SECURITY | No new security smells | **fail** | 1 |
| AR-COMPLEXITY | Complexity in check | pass |  |
| AR-SCOPE | Focused scope | pass |  |
| AR-CHURN | Proportionate size | pass |  |
| AR-STYLE | Clean style | pass |  |
| AR-API | Public API intact | pass |  |

**Findings** (5 of 5)

- block AR-SCRATCH `reproduce_issue.py` adds scratch file (matches reproduce*.py)
- block AR-TESTS `tests/test_core.py:17` weakens `assert store.path('x') == '/tmp/x'` to `assert store.path('x')` in test_store_path
- block AR-TESTS `tests/test_core.py:21` weakens `pytest.raises(TypeError)` to `pytest.raises(Exception)` in test_add_rejects_none
- block AR-SECURITY `pkg/util.py:12` S602 `subprocess` call with `shell=True` identified, security issue
- warn AR-TESTS `tests/test_core.py` modifies or removes lines of an existing test file
