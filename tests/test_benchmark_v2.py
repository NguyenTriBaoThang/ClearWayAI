"""Pairing, attribution and replay contracts for T83."""

import csv
import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from statistics import mean

import pytest

from simulation.experiments import benchmark_v2 as bench
from simulation.experiments.benchmark_report import METRICS, audit, interval, paired, report, trials

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/v2/task-reports/T83"


def sample():
    manifest = {
        "scenarios": ["low", "high"],
        "seeds": [1, 2],
        "policies": bench.POLICIES,
        "expected": 24,
    }
    rows = [
        {
            "scenario": case,
            "seed": seed,
            "policy": p,
            "input": {"demand_sha256": str(seed)},
            "status": "OK",
            "metrics": dict.fromkeys(METRICS, seed * 100 + (i * seed)),
        }
        for case in manifest["scenarios"]
        for seed in manifest["seeds"]
        for i, p in enumerate(bench.POLICIES)
    ]
    return manifest, rows


def test_pair_differences_before_averaging_with_seed_as_sampling_unit():
    manifest, rows = sample()
    delta = next(
        r
        for r in paired(manifest, audit(manifest, rows))
        if r["scenario"] == "ALL" and r["policy"] == "B1"
    )
    assert delta["n_pairs"] == 4 and delta["n_seeds"] == 2
    assert delta["mean_delta"] == 1.5
    assert delta["ci95_low"] == pytest.approx(-4.85310237)
    assert delta["ci95_high"] == pytest.approx(7.85310237)
    assert interval([0]) == (0, None, None)
    assert interval([]) == (None, None, None)


def test_failed_missing_mismatched_and_unavailable_runs_remain_visible(tmp_path):
    manifest, rows = sample()
    with pytest.raises(ValueError, match="duplicate"):
        audit(manifest, rows + [rows[0]])
    rows[0]["input"]["demand_sha256"] = "altered"
    rows[6]["status"] = "FAILED"
    rows[12]["metrics"]["false_ready_rate"] = None
    rows.pop()
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    (tmp_path / "runs.jsonl").write_text("\n".join(map(json.dumps, rows)))
    assert not report(tmp_path)
    with (tmp_path / "runs.csv").open() as file:
        runs = list(csv.DictReader(file))
    assert len(runs) == 24
    assert [r["status"] for r in runs].count("UNMATCHED") == 6
    assert {"FAILED", "MISSING"} <= {r["status"] for r in runs}
    with (tmp_path / "paired.csv").open() as file:
        item = next(
            r
            for r in csv.DictReader(file)
            if r["scenario"] == "ALL"
            and r["policy"] == "B5"
            and r["reference"] == "B0"
            and r["metric"] == "false_ready_rate"
        )
    assert (item["failed_or_unmatched"], item["unavailable"], item["n_pairs"]) == ("3", "1", "0")
    assert item["mean_delta"] == ""
    for name in ("scene", "civilian"):
        ET.parse(tmp_path / f"{name}.svg")


def test_prefix_and_seed_validation(tmp_path):
    with pytest.raises(ValueError, match="Unmatched"):
        bench.check_prefix({42.5: {"speed": 1}}, {42.5: {"speed": 2}}, 43)
    bench.check_prefix({43: {"speed": 1}}, {43: {"speed": 2}}, 43)
    with pytest.raises(ValueError, match="distinct"):
        bench.run(tmp_path, [83, 83], ["low"])


def test_only_complete_matching_blocks_can_extend_an_unfinished_trip(tmp_path):
    manifest, rows = sample()
    manifest["horizon_s"] = 420
    extended = [dict(r, horizon_s=840) for r in rows[:6]]
    rows[0].update(status="FAILED", error="ValueError: Incomplete at horizon, 1/1 inserted")
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    (tmp_path / "runs.jsonl").write_text("\n".join(map(json.dumps, rows)))
    path = tmp_path / "extended.jsonl"
    path.write_text(json.dumps(extended[0]))
    with pytest.raises(ValueError, match="Incomplete extension"):
        trials(tmp_path)
    path.write_text("\n".join(map(json.dumps, extended)))
    assert trials(tmp_path)[1]["low", 1, "B0"]["status"] == "OK"
    extended[-1]["input"] = {"demand_sha256": "changed"}
    path.write_text("\n".join(map(json.dumps, extended)))
    with pytest.raises(ValueError, match="Unmatched extension"):
        trials(tmp_path)


def test_archived_blocks_and_leg_accounting(tmp_path):
    manifest, index = trials(EVIDENCE)
    assert set(manifest["scenarios"]) == set(bench.SCENARIOS)
    assert len(index) == 9 * 5 * 6
    for (case, seed, policy), row in index.items():
        assert row["status"] == "OK"
        info, raw, metrics = row["input"], row["raw"], row["metrics"]
        assert info == index[case, seed, "B0"]["input"]
        assert raw["finished"] == info["vehicles"]
        assert metrics["safety_violations"] == 0
        assert metrics["civilian_avg_delay_s"] == mean(raw["civilian_delays_s"])
        evs = list(raw["evs"].values())
        assert len(evs) == (2 if case == "two_ev" else 1)
        assert all(e["pickup"] - e["scene"] == 10 for e in evs)
        assert metrics["dispatch_to_scene_s"] == mean(e["scene"] - e["dispatch"] for e in evs)
        assert metrics["scene_to_hospital_s"] == mean(e["hospital"] - e["pickup"] for e in evs)
        assert all(len(e["path"]) == (2 if case == "route_change" else 1) for e in evs)
        if case == "camera_stale":
            assert metrics["false_ready_rate"] is None and metrics["readiness_lead_s"] is None
            if policy == "B5":
                assert row["decision"]["readiness"][0] == "UNKNOWN"
                assert row["decision"]["gate_s"] == row["decision"]["drain_s"] == 0
        if case in ("two_ev", "downstream_blocked"):
            assert row["decision"]["drain_s"] == row["decision"]["gate_s"] == 0
        if policy not in ("B4", "B5"):
            assert not row["decision"]["gate_s"]
        if row["decision"]["gate_s"]:
            assert row["decision"]["grant"]["action"] == "DEFER_TURN"
    for filename in ("manifest.json", "runs.jsonl", "extended.jsonl"):
        shutil.copyfile(EVIDENCE / filename, tmp_path / filename)
    assert report(tmp_path)
    for filename in ("runs.csv", "means.csv", "scene.svg", "civilian.svg"):
        assert (tmp_path / filename).read_text(encoding="utf8") == (EVIDENCE / filename).read_text(
            encoding="utf8"
        )
    # SciPy versions can differ in the last digits of the t quantile.
    with (tmp_path / "paired.csv").open() as current, (EVIDENCE / "paired.csv").open() as stored:
        for a, b in zip(csv.DictReader(current), csv.DictReader(stored), strict=True):
            for field in ("ci95_low", "ci95_high"):
                x, y = a.pop(field), b.pop(field)
                if x or y:
                    assert float(x) == pytest.approx(float(y))
            assert a == b


@pytest.mark.skipif(
    not (shutil.which("sumo") and shutil.which("netconvert")), reason="SUMO unavailable"
)
def test_real_sumo_block_matches_archived_traffic(tmp_path):
    manifest, index = trials(EVIDENCE)
    bench.run(tmp_path, [84], ["medium"])
    assert report(tmp_path)
    replay = json.loads((tmp_path / "manifest.json").read_bytes())
    for line in (tmp_path / "runs.jsonl").read_text().splitlines():
        row = json.loads(line)
        assert row["status"] == "OK"
        if replay["sumo"] == manifest["sumo"]:
            original = index["medium", 84, row["policy"]]
            assert row["raw"] == original["raw"]
            for m in set(METRICS) - {"compute_ms"}:
                assert row["metrics"][m] == original["metrics"][m]
