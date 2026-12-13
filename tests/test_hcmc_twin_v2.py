"""The web twin must remain tied to the T80 replay, in SUMO metres."""

import json
import math
import shutil
import xml.etree.ElementTree as ET

import pytest

from simulation.experiments.export_hcmc_twin import (
    OUTPUT,
    ROOT,
    SOURCE,
    geometry,
    observation,
    position,
    trajectory,
)
from simulation.experiments.shadow_corridor import run_pair


def read(name):
    return json.loads((OUTPUT / name).read_bytes())


def test_longitudinal_distance_is_not_a_chord():
    lane = ET.Element("lane", length="20", shape="2,3 2,8 7,8")
    assert position(lane, 12) == [3, 8]
    with pytest.raises(ValueError, match="outside"):
        position(lane, 21)


def test_clip_and_sumo_are_independent_time_bases():
    twin = read("hcmc.json")
    camera = twin["camera"]
    assert camera == json.loads(json.dumps(observation()))
    assert camera["mode"] == "DEMO_FIXTURE" and twin["mode"] == "ISOLATED_SUMO"
    assert len(set(camera["frames"])) > 1
    assert camera["edge"] != twin["anchor"]
    assert camera["samples"][0]["frame"] == twin["reviewFrame"]
    evidence = json.loads((ROOT / "docs/v2/task-reports/T80-replay.json").read_bytes())
    assert twin["run"] == evidence["simulated"]["runs"]["v2"]
    assert twin["recorded"] == evidence["simulated"]["completed_at"]


def test_real_graph_buildings_and_mission_direction():
    twin = read("hcmc.json")
    graph, trace = twin["graph"], twin["trace"]
    buildings = read("footprints.json")
    assert graph["projection"] == buildings["projection"]
    assert graph["offset"] == buildings["offset"]
    assert buildings["license"] == "ODbL 1.0"
    assert buildings["buildings"] and all(len(b["ring"]) >= 3 for b in buildings["buildings"])
    assert len(graph["route"]) == 7
    assert len(graph["nodes"]) == 4
    for node in graph["nodes"]:
        assert node["gate"] != node["exit"]
        assert all(math.dist(node[key], node["center"]) < 100 for key in ("gate", "exit"))
    ev = {
        i * trace["step"]: row
        for i, frame in enumerate(trace["frames"])
        for row in frame
        if row[0] == trace["ev"]
    }
    assert min(ev) < twin["run"]["scene_s"] < max(ev) < twin["run"]["arrival_s"]
    # parking=true moves the ambulance laterally off the driving lane at the stop.
    arrival = twin["run"]["scene_s"]
    stop = graph["stops"]["scene"]
    assert math.dist(ev[arrival - trace["step"]][1:3], stop) < 0.1
    _, x, y, heading, _ = ev[arrival]
    angle = math.radians(heading)
    assert abs((x - stop[0]) * math.sin(angle) + (y - stop[1]) * math.cos(angle)) < 0.1
    assert math.dist([x, y], stop) < 12  # inside the rendered scene zone
    assert math.dist(ev[max(ev)][1:3], graph["stops"]["hospital"]) < 10
    assert len(trace["fleet"]) == sum(twin["run"]["vehicles"].values())


def test_compacted_replay_matches_actual_vehicle_frames(tmp_path):
    if not all(shutil.which(name) for name in ("sumo", "netconvert")):
        pytest.skip("Requires Eclipse SUMO and netconvert")
    twin = read("hcmc.json")
    spec = json.loads((SOURCE / "manifest.json").read_bytes())
    report = run_pair("FREE", export_v2=tmp_path)
    assert report["runs"]["v2"] == twin["run"]
    assert geometry(ET.parse(tmp_path / "corridor.net.xml").getroot(), spec) == twin["graph"]
    assert trajectory(tmp_path / "trace.xml", spec["demand"]["step_s"]) == twin["trace"]
