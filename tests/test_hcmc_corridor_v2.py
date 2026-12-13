"""T79 offline map provenance, matched demand and physical SUMO replay checks."""

import json
import shutil
import xml.etree.ElementTree as ET
from itertools import product

import pytest

from simulation.experiments.hcmc_corridor import (
    SOURCE,
    build_network,
    check_geometry,
    demand,
    prepare_map,
    protect,
    replay,
)


@pytest.fixture
def spec():
    return json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))


def test_signal_evidence_and_geography(tmp_path, spec):
    target = tmp_path / "input.osm.xml"
    prepare_map(spec, target)
    nodes = ET.parse(target).findall("node[tag]")
    assert len(nodes) == 4
    assert spec["demand"]["measured_inputs"] is None
    spec["signals"]["411926403"]["osm_signal_nodes"] = ["411918640"]
    with pytest.raises(ValueError, match="signal head"):
        prepare_map(spec, target)


def test_mixed_demand_is_repeatable_and_keeps_one_ev_policy(spec):
    traffic = spec["demand"]
    route = [f"408246393#{i}" for i in range(7)]
    outputs, policies = set(), set()
    for mix, seed in product(traffic["mixes"], traffic["seeds"]):
        root = demand(spec, route, mix, seed)
        assert ET.tostring(root) == ET.tostring(demand(spec, route, mix, seed))
        outputs.add(ET.tostring(root))
        ev = root.find("vehicle[@id='ev']")
        kind = root.find("vType[@id='ambulance']")
        assert kind.attrib["vClass"] == "passenger"
        assert not any(key.startswith("jm") for key in kind.attrib)
        assert ev.find("stop").attrib["lane"] == spec["mission"]["scene"]["lane"]
        policies.add((ET.tostring(kind), ET.tostring(ev)))
    assert len(outputs) == 6 and len(policies) == 1


def test_network_connections_gateway_and_repeated_arrival(tmp_path, spec):
    netconvert, sumo = shutil.which("netconvert"), shutil.which("sumo")
    if not netconvert or not sumo:
        pytest.skip("Install SUMO and netconvert for the physical replay")
    route = build_network(spec, tmp_path, netconvert)
    net = ET.parse(tmp_path / "corridor.net.xml").getroot()
    crossings = {edge.attrib["id"] for edge in net.findall("edge[@function='crossing']")}
    assert len(crossings) == 19
    for node in spec["signals"]:
        controlled = {c.attrib["to"] for c in net.findall(f"connection[@tl='{node}']")}
        assert len(crossings & controlled) == 4
    assert len(net.findall("tlLogic")) == 4
    assert len(route) == 7
    first = replay(spec, route, tmp_path, "motorcycle_heavy", 80, sumo)
    assert first == replay(spec, route, tmp_path, "motorcycle_heavy", 80, sumo)
    assert first["arrival_s"] > first["scene_s"] + spec["mission"]["scene"]["dwell_s"]
    spec["program"]["yellow_s"] = 1
    with pytest.raises(ValueError, match="Yellow"):
        protect(net, "411926403", spec)
    for c in net.findall("connection[@from='408246393#3'][@to='408246393#4']"):
        net.remove(c)
    with pytest.raises(ValueError, match="through connection"):
        check_geometry(net, spec)
