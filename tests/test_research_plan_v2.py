"""Check the proposed T86 experiment against recorded T83 and T70 evidence."""

import csv
import json
from itertools import product
from pathlib import Path

from data.scripts import validate_hcmc_pilot
from scripts.package_release import CORE_DELIVERABLES
from simulation.experiments import benchmark_v2

DOCS = Path(__file__).resolve().parents[1] / "docs/v2"
DESIGN = json.loads((DOCS / "T86-design.json").read_bytes())
REFERENCE = json.loads((DOCS / DESIGN["reference"]).read_bytes())


def test_held_out_blocks_are_disjoint_and_span_the_cycle():
    assert DESIGN["status"] == "PROPOSED"
    assert DESIGN["mode"] == REFERENCE["mode"] == "ISOLATED_SUMO"
    splits = DESIGN["seed_ranges_inclusive"]
    assert set(splits) == {"train", "validation", "calibration", "test"}
    used = set(REFERENCE["seeds"]) | set(range(101, 141))  # T71 episodes
    for start, end in splits.values():
        seeds = range(start, end + 1)
        assert seeds and used.isdisjoint(seeds)
        used.update(seeds)
    phases = DESIGN["dispatch_cycle_fractions"]
    assert phases == [i / 8 for i in range(8)]
    first, last = splits["test"]
    blocks = set(product(REFERENCE["scenarios"], range(first, last + 1), phases))
    assert len(blocks) == 2160
    assert DESIGN["horizon_s"] == [benchmark_v2.END, 2 * benchmark_v2.END]


def test_controls_and_outcomes_exist_in_recorded_benchmark():
    assert DESIGN["controls"] == REFERENCE["policies"] == list(benchmark_v2.POLICIES)
    assert REFERENCE["scenarios"] == list(benchmark_v2.SCENARIOS)
    assert DESIGN["primary_control"] == "B5"
    assert DESIGN["candidate"] == "MPC"
    assert set(DESIGN["ablations"]) == {"POINT", "LOCAL", "RULE", "FIFO"}
    assert DESIGN["exploratory"] == ["PPO"]
    with (DOCS / DESIGN["reference"]).with_name("runs.csv").open(encoding="utf8") as source:
        reader = csv.DictReader(source)
        assert {DESIGN["primary_metric"], *DESIGN["guardrails"]} <= set(reader.fieldnames)
        rows = list(reader)
    expected = set(product(REFERENCE["scenarios"], REFERENCE["seeds"], DESIGN["controls"]))
    assert len(rows) == len(expected)
    assert {(r["scenario"], int(r["seed"]), r["policy"]) for r in rows} == expected


def test_review_is_blocked_and_excludes_project_replay():
    review = DESIGN["field_review"]
    assert review["decision"] == "NO_GO"
    assert review["status"] == "BLOCKED_EXTERNAL"
    assert review["approved_cameras"] == review["approved_phase_feeds"] == []
    assert review["permitted_field_actions"] == []
    assert review["operator_approval"] == review["independent_safety_review"] == "PENDING"
    audit = validate_hcmc_pilot.run()
    candidates = {
        key for key, value in audit["sources"].items() if value["status"] == "BLOCKED_EXTERNAL"
    }
    assert set(review["camera_candidates"]) == candidates
    assert candidates and "clearway-road-replay" not in candidates
    for key in candidates:
        evidence = audit["sources"][key]
        assert evidence["sessions"] == evidence["reviewed_frames"] == 0
        assert evidence["metrics"] is None


def test_review_bundle_includes_design_and_decision_record():
    for path in ("T86-design.json", "research-plan.md", "field-pilot.md", "task-reports/T86.md"):
        assert "docs/v2/" + path in CORE_DELIVERABLES
        assert (DOCS / path).stat().st_size > 0
