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
    signal_approaches,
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
    import base64
    import io

    from PIL import Image

    twin = read("hcmc.json")
    camera = twin["camera"]
    expected = json.loads(json.dumps(observation()))
    assert {k: v for k, v in camera.items() if k != "frames"} == {
        k: v for k, v in expected.items() if k != "frames"
    }
    assert len(camera["frames"]) == len(expected["frames"])
    for got_b64, exp_b64 in zip(camera["frames"], expected["frames"], strict=True):
        got_img = Image.open(io.BytesIO(base64.b64decode(got_b64)))
        exp_img = Image.open(io.BytesIO(base64.b64decode(exp_b64)))
        assert got_img.size == exp_img.size
        assert got_img.mode == exp_img.mode
        assert got_img.tobytes() == exp_img.tobytes()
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
    network = ET.parse(tmp_path / "corridor.net.xml").getroot()
    assert geometry(network, spec) == twin["graph"]
    assert trajectory(tmp_path / "trace.xml", spec["demand"]["step_s"]) == twin["trace"]
    lanes = {lane.get("id"): lane for lane in network.findall("edge/lane")}
    widths = {
        lane["id"]: lane["width"] for lane in twin["graph"]["lanes"] if lane["kind"] == "road"
    }
    checked = set()
    start = twin["run"]["scene_s"]
    stop = spec["mission"]["scene"]
    for tick in ET.parse(tmp_path / "trace.xml").findall("timestep"):
        for vehicle in tick.findall("vehicle"):
            lane = vehicle.attrib["lane"]
            if lane.startswith(":"):  # SUMO internal junction curves
                continue
            center = position(lanes[lane], float(vehicle.get("pos")))
            front = [float(vehicle.get(k)) for k in ("x", "y")]
            if (
                vehicle.get("id") == "ev"
                and start <= float(tick.get("time")) < start + stop["dwell_s"]
            ):
                # The first parked FCD frame retains a residual speed of 0.04 m/s.
                assert lane == stop["lane"]
                assert math.dist(front, twin["graph"]["stops"]["scene"]) == pytest.approx(
                    5.8, abs=0.02
                )
                continue
            assert math.dist(front, center) <= widths[lane] / 2 + 0.02
            checked.add(vehicle.get("type"))
    assert checked == set(twin["trace"]["fleet"])
    for node in twin["graph"]["nodes"]:
        tls = network.find(f"tlLogic[@id='{node['id']}']")
        assert tls.get("programID") == twin["program"]
        for approach in node["approaches"]:
            edge = network.find(f"edge[@id='{approach['edge']}']")
            assert edge.get("to") == node["id"]
            for index in approach["links"]:
                assert approach["phases"] == [
                    [float(p.get("duration")), p.get("state")[index]] for p in tls.findall("phase")
                ]


def test_do_not_display_one_permissive_head_for_different_movements():
    net = ET.fromstring("""<net>
      <tlLogic id="n" type="static" offset="0"><phase duration="10" state="Gr"/></tlLogic>
      <edge id="a" to="n"/>
      <connection tl="n" from="a" fromLane="1" linkIndex="0"/>
      <connection tl="n" from="a" fromLane="2" linkIndex="1"/>
    </net>""")
    with pytest.raises(ValueError, match="divergent"):
        signal_approaches(net, "n")
