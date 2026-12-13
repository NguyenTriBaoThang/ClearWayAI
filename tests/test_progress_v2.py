"""T87 progress checks distinguish absent, skipped, failed and blocked work."""

import json

import pytest

from scripts.check_progress import EVIDENCE, MATRIX, audit, results


def test_evidence_covers_each_historical_task():
    modules = json.loads(EVIDENCE.read_bytes())["modules"]
    counts, findings = audit(MATRIX, modules)
    assert sum(counts.values()) == 86
    assert not findings
    removed = "tests/test_benchmark_v2.py"
    del modules[removed]
    assert any("T83" in issue and removed in issue for issue in audit(MATRIX, modules)[1])


def test_report_preserves_failures_and_skips(tmp_path):
    report = tmp_path / "report.xml"
    report.write_text(
        '<testsuite><testcase classname="tests.test_x" name="success"/>'
        '<testcase classname="tests.test_x.Check" name="bad"><failure/></testcase>'
        '<testcase classname="tests.test_x" name="missing"><skipped/></testcase>'
        '<testcase classname="tests.test_x" name="setup"><error/></testcase></testsuite>',
        encoding="utf8",
    )
    assert results(report) == {
        "tests/test_x.py": {"passed": 1, "failed": ["bad", "setup"], "skipped": ["missing"]}
    }
    report.write_text("<testsuite/>", encoding="utf8")
    with pytest.raises(ValueError, match="Empty"):
        results(report)


def test_duplicate_status_rows_do_not_count_twice(tmp_path):
    matrix = tmp_path / "invalid.md"
    row = "| T01 | audit | VERIFIED | [a](README.md) | [b](README.md) | [c](README.md) | x |"
    matrix.write_text(row + "\n" + row, encoding="utf8")
    with pytest.raises(ValueError, match="Duplicate"):
        audit(matrix, {}, root=tmp_path)
