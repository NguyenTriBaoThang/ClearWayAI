"""Audit T01–T86 links against a recorded or fresh pytest JUnit report. Never edit task states."""

import argparse
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "docs/v2/completion-matrix.md"
EVIDENCE = MATRIX.parent / "task-reports/T87-regression.json"


def results(report: Path) -> dict:
    modules: dict[str, dict] = {}
    for case in ET.parse(report).iter("testcase"):
        # pytest may append a TestClass name to the import path.
        parts = case.get("classname", "").split(".")
        index = next((n for n, part in enumerate(parts) if part.startswith("test_")), None)
        if index is None:
            raise ValueError(f"Unmapped test case: {case.attrib}")
        file = "/".join(parts[: index + 1]) + ".py"
        entry = modules.setdefault(file, {"passed": 0, "failed": [], "skipped": []})
        if case.find("failure") is not None or case.find("error") is not None:
            entry["failed"].append(case.attrib["name"])
        elif case.find("skipped") is not None:
            entry["skipped"].append(case.attrib["name"])
        else:
            entry["passed"] += 1
    if not modules:
        raise ValueError("Empty test report")
    return modules


def audit(
    matrix: Path, modules: dict, *, root: Path = ROOT, strict: bool = False
) -> tuple[Counter, list[str]]:
    counts: Counter = Counter()
    findings = []
    seen = set()
    for line in matrix.read_text(encoding="utf8").splitlines():
        if not line.startswith("| T"):
            continue
        task, _, status, code, test, evidence, notes = (
            cell.strip() for cell in line.strip("|").split("|")
        )
        if task in seen or status not in {"VERIFIED", "FAILED", "BLOCKED"}:
            raise ValueError(f"Duplicate task or invalid state: {task}")
        seen.add(task)
        counts[status] += 1
        if status != "VERIFIED" and not notes:
            findings.append(f"{task} missing reason")
        if strict and status != "VERIFIED":
            findings.append(f"{task} {status}")
        for column, field in enumerate((code, test, evidence)):
            link = re.fullmatch(r"\[[^\]]+\]\(([^)]+)\)", field)
            if not link:
                raise ValueError(f"{task} invalid link: {field}")
            path = (matrix.parent / link[1]).resolve()
            relative = path.relative_to(root).as_posix()
            if not path.is_file() or not path.stat().st_size:
                findings.append(f"{task} missing {relative}")
            if column == 1:
                checks = modules.get(relative)
                if not checks or not checks["passed"] or checks["skipped"]:
                    findings.append(f"{task} insufficient test evidence: {relative}")
    expected = {f"T{i:02}" for i in range(1, 87)}
    if seen != expected:
        findings.append(f"Task coverage mismatch: {sorted(seen ^ expected)}")
    for name, checks in modules.items():
        if checks["failed"]:
            findings.append(f"Failed tests in {name}: {checks['failed']}")
    return counts, findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--junit", type=Path, help="Use fresh pytest --junitxml results")
    parser.add_argument(
        "--strict", action="store_true", help="Also fail on review gaps or blockers"
    )
    args = parser.parse_args()
    try:
        modules = (
            results(args.junit) if args.junit else json.loads(EVIDENCE.read_bytes())["modules"]
        )
        counts, findings = audit(MATRIX, modules, strict=args.strict)
    except (OSError, ValueError, KeyError, ET.ParseError) as exc:
        print(f"Audit error: {exc}")
        return 1
    print(f"Matrix: {MATRIX}")
    print(f"Evidence: {args.junit or EVIDENCE}")
    print(" | ".join(f"{key} {counts[key]}" for key in ("VERIFIED", "FAILED", "BLOCKED")))
    for finding in findings:
        print(finding)
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
