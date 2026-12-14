"""Verify published simulation figures against the paired T105 artifacts."""

import csv
import json
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs/v2"
STUDY = DOCS / "task-reports/T105"


def decimal_vi(value: str) -> str:
    return f"{float(value):.2f}".replace(".", ",")


def test_reproduction_card_uses_primary_group_only():
    guide = (DOCS / "reproduction.md").read_text(encoding="utf-8")
    audit = json.loads((STUDY / "audit.json").read_text(encoding="utf-8"))
    assert f"{audit['status_counts']['OK']} dòng đánh giá" in guide
    assert f"{audit['unique_sumo_outcomes']} lượt mô phỏng" in guide
    assert audit["field"]["status"] in (DOCS / "readiness.md").read_text(encoding="utf-8")
    with (STUDY / "summary.csv").open(encoding="utf-8") as source:
        means = {
            (row["policy"], row["metric"]): decimal_vi(row["mean"])
            for row in csv.DictReader(source)
            if row["scenario"] == "CORE" and row["n"] == "90"
        }
    expected = []
    for policy in (f"B{i}" for i in range(7)):
        arrival = means[policy, "dispatch_to_scene_s"]
        side = means[policy, "side_p95_wait_s"]
        expected.append(f"| {policy} | {arrival} | {side} |")
    assert [line for line in guide.splitlines() if line.startswith("| B")] == expected


def test_side_delay_uses_unrounded_pair_difference():
    with (STUDY / "paired.csv").open(encoding="utf-8") as source:
        delta = next(
            row["mean_delta"]
            for row in csv.DictReader(source)
            if row["scenario"] == "CORE"
            and row["policy"] == "B4"
            and row["reference"] == "B3"
            and row["metric"] == "side_p95_wait_s"
        )
    for path in [DOCS / "reproduction.md", DOCS.parents[1] / "README.md"]:
        assert decimal_vi(delta) + " giây" in path.read_text(encoding="utf-8")


def test_link_check_skips_dependencies_but_checks_district(tmp_path, monkeypatch):
    from scripts import verify_markdown_links as links

    monkeypatch.setattr(links, "REPO_ROOT", str(tmp_path))
    for name in ("node_modules", ".venv-t108", "dist", "district"):
        directory = tmp_path / name
        directory.mkdir()
        (directory / "README.md").write_text("[guide](guide.md)", encoding="utf-8")
    assert not links.check_markdown_links()
    (tmp_path / "district/guide.md").touch()
    assert links.check_markdown_links()
