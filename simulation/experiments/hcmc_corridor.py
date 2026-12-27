"""Build and replay the pinned Điện Biên Phủ extract with local SUMO tools."""

import argparse
import hashlib
import json
import math
import random
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from itertools import pairwise, product
from pathlib import Path

from controller.routing.gis_router import haversine_meters
from controller.safety.signal_safety_gateway import SignalSafetyGateway

SCENARIOS = Path(__file__).resolve().parents[1] / "scenarios"
SOURCE = SCENARIOS / "hcmc_dien_bien_phu"


def write_xml(root, path):
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def digest(path):
    data = path.read_bytes()
    if path.suffix in {".xml", ".json", ".txt", ".csv"}:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def prepare_map(spec, path):
    road = spec["map"]
    source = SOURCE / road["extract"]
    if digest(source) != road["sha256"]:
        raise ValueError("OSM extract checksum mismatch")
    osm = ET.parse(source).getroot()
    nodes = {n.attrib["id"]: n for n in osm.findall("node")}
    main = osm.find(f"way[@id='{road['main_way']}']")
    if main is None:
        raise ValueError("Missing arterial way")
    refs = [n.attrib["ref"] for n in main.findall("nd")]
    tags = {t.attrib["k"]: t.attrib["v"] for t in main.findall("tag")}
    if (
        tags["oneway"] != "yes"
        or int(tags["lanes"]) != road["lanes"]
        or [i for i in refs if i in road["route_nodes"]] != road["route_nodes"]
    ):
        raise ValueError("OSM direction, lane count or route changed")

    def distance(a, b):
        return haversine_meters(
            *(float(nodes[i].attrib[k]) for i in (a, b) for k in ("lat", "lon"))
        )

    length = sum(distance(a, b) for a, b in pairwise(refs))
    if not 1000 <= length <= 3000 or abs(length - road["length_m"]) > 0.1:
        raise ValueError("Unexpected corridor length")
    for junction, signal in spec["signals"].items():
        if not signal["osm_signal_nodes"]:
            raise ValueError("Missing signal evidence")
        for head in signal["osm_signal_nodes"]:
            if (
                nodes[head].find("tag[@k='highway'][@v='traffic_signals']") is None
                or distance(junction, head) > 30
            ):
                raise ValueError("Unverified OSM signal head")
    # Collapse approach heads onto junctions. Keep the original crossing inventory in the extract.
    for nid, node in nodes.items():
        for tag in node.findall("tag"):
            node.remove(tag)
        if nid in spec["signals"]:
            ET.SubElement(node, "tag", k="highway", v="traffic_signals")
    for way in osm.findall("way"):
        for key, value in (("sidewalk", "both"), ("maxspeed", str(road["missing_maxspeed_kmh"]))):
            if way.find(f"tag[@k='{key}']") is None:
                ET.SubElement(way, "tag", k=key, v=value)
    write_xml(osm, path)


def protect(net, node, spec):
    program = spec["program"]
    links = sorted(
        net.findall(f"connection[@tl='{node}']"), key=lambda c: int(c.attrib["linkIndex"])
    )
    requests = sorted(
        net.findall(f"junction[@id='{node}']/request"), key=lambda r: int(r.attrib["index"])
    )
    if [int(c.attrib["linkIndex"]) for c in links] != list(range(len(requests))):
        raise ValueError("Ambiguous signal movement index")
    origins = ["walk" if c.attrib["to"].startswith(":") else c.attrib["from"] for c in links]
    if origins.count("walk") != 4:
        raise ValueError("Expected four controlled crosswalks")
    phases = []
    for origin in dict.fromkeys(origins):
        kind = "arterial" if origin.startswith(spec["map"]["main_way"] + "#") else "side"
        if origin == "walk":
            kind = "pedestrian"
        green = "".join("G" if src == origin else "r" for src in origins)
        clearance = program["pedestrian_clearance_s" if origin == "walk" else "all_red_s"]
        phases.extend(
            [
                (program[kind + "_s"], green),
                (program["yellow_s"], green.replace("G", "y")),
                (clearance, "r" * len(links)),
            ]
        )
    SignalSafetyGateway().review_sumo_cycle(phases, origins, [r.attrib["foes"] for r in requests])
    logic = net.find(f"tlLogic[@id='{node}']")
    logic.set("programID", program["id"])
    for old in logic.findall("phase"):
        logic.remove(old)
    for seconds, state in phases:
        ET.SubElement(logic, "phase", duration=str(seconds), state=state)


def check_geometry(net, spec):
    road = spec["map"]
    edges = {e.attrib["id"]: e for e in net.findall("edge") if not e.get("function")}
    turns = {(c.attrib["from"], c.attrib["to"], c.attrib["dir"]) for c in net.findall("connection")}
    route: list[str] = []
    if {tl.attrib["id"] for tl in net.findall("tlLogic")} != set(spec["signals"]):
        raise ValueError("Unexpected signal inventory")
    for i, (start, end) in enumerate(pairwise(road["route_nodes"])):
        eid = f"{road['main_way']}#{i}"
        edge = edges[eid]
        lanes = [lane for lane in edge.findall("lane") if lane.get("allow") != "pedestrian"]
        if (
            edge.get("from") != start
            or edge.get("to") != end
            or len(lanes) != road["lanes"]
            or any(lane.get("allow") != "pedestrian" for lane in edges["-" + eid].findall("lane"))
        ):
            raise ValueError("Incorrect arterial direction or lanes")
        if route and (route[-1], eid, "s") not in turns:
            raise ValueError("Missing through connection")
        route.append(eid)
        if start in spec["signals"]:
            side = spec["signals"][start]
            if (side["feeder"], eid, side["turn"]) not in turns or (
                side["feeder"],
                side["exit"],
                "s",
            ) not in turns:
                raise ValueError("Missing feeder connection")
    for lane in net.findall("edge/lane"):
        points = [tuple(map(float, p.split(","))) for p in lane.attrib["shape"].split()]
        if (
            not float(lane.attrib["length"]) > 0
            or len(points) < 2
            or not all(math.isfinite(v) for point in points for v in point)
        ):
            raise ValueError("Invalid lane geometry")
    for name in ("scene", "hospital"):
        stop = spec["mission"][name]
        lane = net.find(f"edge/lane[@id='{stop['lane']}']")
        if lane is None or not 0 < stop["position_m"] < float(lane.attrib["length"]):
            raise ValueError("Mission stop outside lane")
    return route


def build_network(spec, output, netconvert):
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        prepare_map(spec, work / "input.osm.xml")
        subprocess.run(
            [
                netconvert,
                "--osm-files",
                "input.osm.xml",
                "--output-file",
                "base.net.xml",
                "--geometry.remove",
                "--no-turnarounds",
                "--osm.sidewalks",
                "--osm.oneway-reverse-sidewalk",
                "--crossings.guess",
                "--output.street-names",
            ],
            cwd=work,
            check=True,
            timeout=30,
            stdout=subprocess.DEVNULL,
        )
        net = ET.parse(work / "base.net.xml").getroot()
    route = check_geometry(net, spec)
    for node in spec["signals"]:
        protect(net, node, spec)
    write_xml(net, output / "corridor.net.xml")
    return route


def demand(spec, route, mix, seed, *, arterial_times: set[int] | None = None):
    rng = random.Random(seed)
    traffic, mission = spec["demand"], spec["mission"]
    weights = traffic["mixes"][mix]
    root = ET.Element("routes")
    fleet = ET.parse(SCENARIOS / "corridor_spillback_emergency.rou.xml")
    for kind in weights:
        vehicle = fleet.find(f"vType[@id='{kind}']")
        if vehicle is None:
            raise ValueError(f"Missing fleet type {kind}")
        # A single feeder lane serves both through and turning vehicles. Keep the queue in order.
        vehicle.attrib.update(lcPushy="0", latAlignment="center", lcSublane="0", minGapLat="0.6")
        root.append(vehicle)
    ET.SubElement(
        root,
        "vType",
        id="ambulance",
        vClass="passenger",
        guiShape="emergency",
        length="6.5",
        width="2.2",
        minGap="1",
        maxSpeed="16.67",
        speedFactor="1",
        speedDev="0",
        accel="2.6",
        decel="4.5",
        tau="1",
    )
    ET.SubElement(root, "route", id="main", edges=" ".join(route))
    for node, side in spec["signals"].items():
        index = spec["map"]["route_nodes"].index(node)
        ET.SubElement(root, "route", id=node + "_cross", edges=side["feeder"] + " " + side["exit"])
        ET.SubElement(
            root, "route", id=node + "_turn", edges=" ".join([side["feeder"], *route[index:]])
        )

    def add(name, path, t):
        kind = rng.choices(list(weights), weights=list(weights.values()))[0]
        ET.SubElement(
            root, "vehicle", id=name, type=kind, route=path, depart=str(t), departLane="best"
        )

    scene, hospital = mission["scene"], mission["hospital"]
    for t in range(traffic["depart_until_s"]):
        if t == mission["depart_s"]:
            ev = ET.SubElement(
                root,
                "vehicle",
                id="ev",
                type="ambulance",
                route="main",
                depart=str(t),
                departLane="best",
                arrivalLane=hospital["lane"].rsplit("_", 1)[1],
                arrivalPos=str(hospital["position_m"]),
            )
            ET.SubElement(
                ev,
                "stop",
                lane=scene["lane"],
                endPos=str(scene["position_m"]),
                duration=str(scene["dwell_s"]),
                parking="true",
            )
        if (
            t in arterial_times
            if arterial_times is not None
            else t % traffic["arterial_interval_s"] == 0
        ):
            add(f"main_{t}", "main", t)
        for offset, node in enumerate(spec["signals"]):
            interval = traffic["feeder_interval_s"]
            if t % interval == offset:
                path = node + ("_turn" if t // interval % 3 == 0 else "_cross")
                add(f"side_{node}_{t}", path, t)
    return root


def replay(spec, route, output, mix, seed, sumo, *, vehicles=None):
    case = output / f"{mix}_{seed}"
    case.mkdir(exist_ok=True)
    if vehicles is None:
        vehicles = demand(spec, route, mix, seed)
    write_xml(vehicles, case / "demand.rou.xml")
    cfg = ET.Element("configuration")
    for section, options in {
        "input": {"net-file": "../corridor.net.xml", "route-files": "demand.rou.xml"},
        "time": {"step-length": spec["demand"]["step_s"], "end": spec["demand"]["end_s"]},
        "processing": {"lateral-resolution": 0.2, "collision.check-junctions": "true"},
        "random_number": {"seed": seed},
        "output": {
            "tripinfo-output": "trips.xml",
            "stop-output": "stops.xml",
            "collision-output": "collisions.xml",
            "vehroute-output": "routes.xml",
            "fcd-output": "trace.xml",
        },
    }.items():
        group = ET.SubElement(cfg, section)
        for name, value in options.items():
            ET.SubElement(group, name, value=str(value))
    write_xml(cfg, case / "replay.sumocfg")
    run = subprocess.run(
        [sumo, "-c", "replay.sumocfg", "--no-step-log"],
        cwd=case,
        capture_output=True,
        text=True,
        timeout=60,
    )
    warnings = run.stderr.splitlines()
    if run.returncode or any("performs emergency braking" not in line for line in warnings):
        raise RuntimeError(f"{case.name}: {run.stderr}")
    trips = ET.parse(case / "trips.xml")
    ev = trips.find("tripinfo[@id='ev']")
    stop = ET.parse(case / "stops.xml").find("stopinfo[@id='ev']")
    actual = ET.parse(case / "routes.xml").find("vehicle[@id='ev']/route")
    mission = spec["mission"]
    if (
        ev is None
        or stop is None
        or actual is None
        or actual.attrib["edges"].split() != route
        or stop.attrib["lane"] != mission["scene"]["lane"]
        or abs(float(stop.attrib["pos"]) - mission["scene"]["position_m"]) > 0.1
        or float(stop.attrib["ended"]) - float(stop.attrib["started"]) < mission["scene"]["dwell_s"]
        or ev.attrib["arrivalLane"] != mission["hospital"]["lane"]
        or abs(float(ev.attrib["arrivalPos"]) - mission["hospital"]["position_m"]) > 0.1
        or {v.attrib["id"] for v in trips.findall("tripinfo") if not v.get("vaporized")}
        != {v.attrib["id"] for v in vehicles.findall("vehicle")}
        or ET.parse(case / "collisions.xml").find("collision") is not None
    ):
        raise ValueError(f"Incomplete or unsafe replay: {case.name}")
    trace = hashlib.sha256()
    for _, element in ET.iterparse(case / "trace.xml"):
        if element.tag == "timestep":
            trace.update(ET.tostring(element))
            element.clear()
    return {
        "mix": mix,
        "seed": seed,
        "emergency_braking_warnings": warnings,
        "vehicles": dict(Counter(v.attrib["type"] for v in vehicles.findall("vehicle"))),
        "scene_s": float(stop.attrib["started"]),
        "arrival_s": float(ev.attrib["arrival"]),
        "demand_sha256": digest(case / "demand.rou.xml"),
        "trace_sha256": trace.hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("simulation/output/hcmc_dien_bien_phu"))
    parser.add_argument("--netconvert", default="netconvert")
    parser.add_argument("--sumo", default="sumo")
    args = parser.parse_args()
    spec = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))
    route = build_network(spec, args.output, args.netconvert)
    cases = product(spec["demand"]["mixes"], spec["demand"]["seeds"])
    results = [replay(spec, route, args.output, mix, seed, args.sumo) for mix, seed in cases]
    report = {
        "scenario": spec["id"],
        "mode": spec["mode"],
        "source": spec["demand"]["source"],
        "time_basis": "seconds from simulated departure clock origin at 0",
        "map_attribution": spec["map"]["attribution"],
        "map_license": spec["map"]["copyright"],
        "simulator": subprocess.check_output([args.sumo, "--version"], text=True).splitlines()[0],
        "network_sha256": digest(args.output / "corridor.net.xml"),
        "route": route,
        "runs": results,
    }
    text = json.dumps(report, indent=2)
    (args.output / "report.json").write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()
