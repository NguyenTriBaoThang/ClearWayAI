"""Operator-visible data must trace back to the same T83 trials on both panels."""

import json
import shutil
import subprocess

import pytest

from controller.routing.gis_router import HCMCRoadGraph
from simulation.experiments import export_operator_demo as demo
from simulation.experiments.benchmark_report import trials


def recording():
    script = demo.OUTPUT.read_text(encoding="utf-8")
    assert script.startswith(demo.PREFIX)
    return json.loads(script.removeprefix(demo.PREFIX).strip().removesuffix(";"))


def test_pair_source_camera_and_timing():
    data = recording()
    manifest, index = trials(demo.EVIDENCE)
    assert data["mode"] == manifest["mode"] == "ISOLATED_SUMO"
    assert data["recorded"] == manifest["started_utc"]
    assert data["route"] == demo.mission(HCMCRoadGraph())
    assert len(data["route"]["points"]) == 3
    assert (
        data["camera"]
        == json.loads((demo.OUTPUT.parent.parent / "twin/hcmc.json").read_bytes())["camera"]
    )
    assert {s["frame"] for s in data["camera"]["samples"]} == {6, 8, 10}
    assert set(data["runs"]) == {"B2", "B4"}
    for key, run in data["runs"].items():
        trial = index[data["scenario"], data["seed"], key]
        assert trial["input"]["demand_sha256"] == data["demand"]
        assert run["ev"] == trial["raw"]["evs"]["ev0"]
        assert run["ev"]["path"] == [data["route"]["path"]]
        assert run["metrics"] == {k: v for k, v in trial["metrics"].items() if k != "compute_ms"}
        assert run["decision"] == {k: v for k, v in trial["decision"].items() if k != "compute_ms"}
        assert len(run["frames"]) == (manifest["horizon_s"] - data["start"]) / data["step"]
        for i, (lights, queue, ev, cars) in enumerate(run["frames"]):
            t = data["start"] + i * data["step"]
            assert len(lights) == 5 and set(lights) <= set("Gyr")
            assert (ev is not None) == (run["ev"]["depart"] <= t < run["ev"]["hospital"])
            assert len(cars) % 2 == 0 and 0 <= queue <= len(cars) // 2
            if t >= run["clear"]:
                assert ev is None and cars == []


def test_gate_expiry_and_vms_scope():
    data = recording()
    b2, v2 = (data["runs"][key] for key in ("B2", "B4"))
    assert b2["frames"][:6] == v2["frames"][:6]
    for i, (lights, *_) in enumerate(v2["frames"]):
        t = data["start"] + i * data["step"]
        if 43 <= t < 49:
            assert lights[4] == "r" and b2["frames"][i][0][4] == "G"
        if 53 <= t < 59:
            assert lights[1] == "G" and b2["frames"][i][0][1] != "G"
    notice = data["advisory"]
    assert (notice["valid_from"], notice["expires_at"], notice["zone"]) == (43.5, 59, "node_b")
    assert notice["alternative_link"] is None
    with pytest.raises(ValueError, match="reviewed"):
        demo.advisory(HCMCRoadGraph(), data["route"], b2["decision"])


@pytest.mark.skipif(
    not (shutil.which("sumo") and shutil.which("netconvert")), reason="SUMO unavailable"
)
def test_fresh_operator_export_matches_every_frame():
    manifest = json.loads((demo.EVIDENCE / "manifest.json").read_bytes())
    if (
        subprocess.check_output(["sumo", "--version"], text=True).splitlines()[0]
        != manifest["sumo"]
    ):
        pytest.skip("T83 recording requires the pinned SUMO version")
    assert json.loads(json.dumps(demo.export())) == recording()
