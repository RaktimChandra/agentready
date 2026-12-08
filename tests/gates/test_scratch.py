from tests.support import run_gate


def test_reproduction_script_fails() -> None:
    result = run_gate("AR-SCRATCH", "scratch_reproduce")
    assert result.status == "fail"
    (finding,) = result.findings
    assert finding.path == "reproduce_issue.py"
    assert "reproduce*.py" in finding.message
    assert result.metrics == {"scratch_files": 1}


def test_new_top_level_file_fails_unless_the_policy_allows_it() -> None:
    assert run_gate("AR-SCRATCH", "scratch_toplevel").status == "fail"
    assert run_gate("AR-SCRATCH", "scratch_toplevel", policy="lenient").status == "pass"


def test_new_module_inside_the_package_passes() -> None:
    assert run_gate("AR-SCRATCH", "scratch_nested_module").status == "pass"
    assert run_gate("AR-SCRATCH", "tests_new_file").status == "pass"


def test_top_level_file_the_reference_also_adds_passes() -> None:
    result = run_gate("AR-SCRATCH", "scratch_toplevel", reference="scratch_toplevel")
    assert result.status == "pass"
