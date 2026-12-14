"""T105 paired audit, failure retention and isolated SUMO integration."""

import csv
import json
import shutil
import xml.etree.ElementTree as ET
from collections import Counter
from statistics import mean

import pytest

from simulation.experiments import final_benchmark as bench
from simulation.experiments import final_report as final
from simulation.experiments.benchmark_metrics import ready_inputs
from simulation.experiments.benchmark_report import read_rows


def csv_rows(path):
    with path.open(encoding="utf8", newline="") as file:
        return list(csv.DictReader(file))


def original():
    manifest = json.loads((bench.OUTPUT / "manifest.json").read_bytes())
    rows = read_rows(bench.OUTPUT / "attempts.jsonl")
    return manifest, rows


def test_pair_by_seed_and_keep_unavailable_counts():
    def pair(value):
        return (
            {"status": "OK", "metrics": {"x": value}},
            {"status": "OK", "metrics": {"x": 0}},
            "x",
        )

    failed = ({"status": "FAILED"}, {"status": "OK"}, "x")
    result = final.paired([[pair(1), pair(3)], [pair(4), pair(None), failed]])
    assert (
        result["n_seeds"],
        result["n_pairs"],
        result["unavailable"],
        result["failed_or_unmatched"],
    ) == (2, 3, 1, 1)
    assert result["mean_delta"] == 3
    assert result["cohen_dz"] == pytest.approx(3 / 2**0.5)
    assert result["ci95_low"] == pytest.approx(-9.706204736)
    assert final.paired([[pair(None)]])["mean_delta"] is None
    assert final.paired([[pair(1)], [pair(1)]])["cohen_dz"] is None


def test_audit_does_not_drop_missing_failed_or_mismatched_runs():
    manifest, rows = original()
    with pytest.raises(ValueError, match="duplicate"):
        final.validate(manifest, rows + [rows[0]])
    rows[0]["input"]["demand_sha256"] = "tampered"
    rows[13]["status"] = "FAILED"
    missing = rows.pop()
    index = final.validate(manifest, rows)
    assert len(index) == manifest["expected"]
    assert {index[rows[0]["scenario"], rows[0]["seed"], p]["status"] for p in bench.POLICIES} == {
        "UNMATCHED"
    }
    assert index[rows[13]["scenario"], rows[13]["seed"], rows[13]["policy"]]["status"] == "FAILED"
    assert index[missing["scenario"], missing["seed"], missing["policy"]]["status"] == "MISSING"


def test_cached_schedule_must_have_identical_metrics():
    manifest, rows = original()
    other = next(r for r in rows if r.get("realization") and r["realization"] != r["policy"])
    other["metrics"]["dispatch_to_scene_s"] += 1
    with pytest.raises(ValueError, match="Inconsistent replay"):
        final.validate(manifest, rows)


def test_no_field_inference_from_demo_or_unmatched_data(tmp_path):
    data = final.field_audit()
    assert data["status"] == "BLOCKED_EXTERNAL"
    assert data["matched_frames"] == 0 and data["count_mae"] is data["queue_mae_m"] is None
    path = tmp_path / "test.json"
    path.write_text(json.dumps({"sessions": [{"mode": "HCMC_FIELD", "split": "test"}]}))
    assert final.field_audit(path)["status"] == "UNMATCHED_ROI"


def test_class_specific_queue_and_entry_clearance():
    frame = {
        "a": {"lane": "edge_a_to_b_1", "type": "motorcycle", "speed": "0"},
        "b": {"lane": "edge_a_to_b_1", "type": "car", "speed": "0"},
        "c": {"lane": "edge_b_to_c_1", "type": "motorcycle", "pos": "10"},
    }
    queue, occupancy, free = ready_inputs(
        frame, "1", {"lengths": {"edge_a_to_b": 100, "edge_b_to_c": 100}}
    )
    assert queue == pytest.approx(8.42) and occupancy == pytest.approx(0.0842)
    assert free


def test_separate_route_changes_and_protected_decisions():
    manifest, rows = original()
    assert manifest["seeds"] == list(bench.SEEDS)
    assert Counter(r["scenario"] for r in rows) == dict.fromkeys(bench.SCENARIOS, 70)
    assert not set(bench.CORE).intersection(bench.DIVERSION)
    for r in rows:
        if r["status"] != "OK":
            assert r["error"]
            continue
        decision = r["decision"]
        assert decision["gate_s"] in (0, 6) and decision["drain_s"] in (0, 6)
        if r["scenario"] == "two_ev":
            assert len(r["raw"]["evs"]) == 2 and decision["drain_s"] == decision["gate_s"] == 0
        if r["scenario"] == "camera_stale":
            assert r["metrics"]["false_ready_rate"] is None
            if r["policy"] in ("B5", "B6"):
                assert decision["drain_s"] == decision["gate_s"] == 0
        if r["policy"] == "B6":
            assert decision["mask"][int(decision["drain_s"] / 6)] and not decision["gate_s"]
            if decision["review"] != "LOWEST_WORST_SCORE":
                assert decision["drain_s"] == 0
        for ev in r["raw"]["evs"].values():
            assert len(ev["path"]) == (2 if r["scenario"] == "route_change" else 1)
            assert ev["pickup"] - ev["scene"] == 10


def test_rebuild_all_tables_and_figures_from_raw(tmp_path):
    for name in ("manifest.json", "attempts.jsonl"):
        shutil.copyfile(bench.OUTPUT / name, tmp_path / name)
    final.report(tmp_path)
    for name in (
        "audit.json",
        "runs.csv",
        "legs.csv",
        "summary.csv",
        "paired.csv",
        "diversion.csv",
        "scene.svg",
        "side.svg",
        "hospital.svg",
    ):
        # SciPy t quantiles can differ in the last digits between platforms.
        if name in ("paired.csv", "diversion.csv"):
            expected = csv_rows(bench.OUTPUT / name)
            actual = csv_rows(tmp_path / name)
            for a, b in zip(actual, expected, strict=True):
                for bound in ("ci95_low", "ci95_high"):
                    if b[bound]:
                        assert float(a.pop(bound)) == pytest.approx(float(b.pop(bound)), abs=1e-6)
                assert a == b
        else:
            assert (tmp_path / name).read_bytes() == (bench.OUTPUT / name).read_bytes()
        if name.endswith(".svg"):
            ET.parse(tmp_path / name)
    rows = csv_rows(tmp_path / "runs.csv")
    assert len(rows) == 840
    scene = next(
        r
        for r in csv_rows(tmp_path / "paired.csv")
        if r["scenario"] == "CORE"
        and r["policy"] == "B5"
        and r["reference"] == "B0"
        and r["metric"] == "dispatch_to_scene_s"
    )
    assert int(scene["n_pairs"]) == len(bench.CORE) * len(bench.SEEDS)

    def average(policy):
        return mean(
            float(r["dispatch_to_scene_s"])
            for r in rows
            if r["policy"] == policy and r["scenario"] in bench.CORE
        )

    assert float(scene["mean_delta"]) == pytest.approx(average("B5") - average("B0"))


@pytest.mark.skipif(not shutil.which("sumo") or not shutil.which("netconvert"), reason="Needs SUMO")
def test_real_motorcycle_block():
    rows = bench.run_one(("moto55", bench.SEEDS[0]))
    assert {r["status"] for r in rows} == {"OK"}
    assert {r["input"]["motorcycles"] for r in rows} == {22}
    assert len({r["input"]["demand_sha256"] for r in rows}) == 1
    assert all(r["metrics"]["safety_violations"] == 0 for r in rows)
