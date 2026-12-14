"""Build a browser replay from the verified T80 pair and the T65 synthetic clip."""

import argparse
import base64
import hashlib
import io
import json
import math
import tempfile
import xml.etree.ElementTree as ET
from itertools import pairwise
from pathlib import Path

from ai.calibration.camera_roi import load_profile
from apps.api.src.camera_providers import LocalReplayProvider
from data.scripts.audit_camera_sources import REGISTRY, LocalReplay, load_sources, replay_path
from simulation.experiments.hcmc_corridor import SOURCE, check_geometry, digest
from simulation.experiments.shadow_corridor import run_pair

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "apps/web/public/twin"


def points(element):
    return [list(map(float, p.split(","))) for p in element.attrib["shape"].split()]


def position(lane, meters):
    """Map longitudinal SUMO distance to its polyline, including length normalization."""
    line = points(lane)
    lengths = [math.dist(a, b) for a, b in pairwise(line)]
    fraction = meters / float(lane.attrib["length"])
    if not 0 <= fraction <= 1:
        raise ValueError("Stop outside lane")
    distance = sum(lengths) * fraction
    for (a, b), length in zip(pairwise(line), lengths, strict=True):
        if length and distance <= length:
            return [round(x + (y - x) * distance / length, 2) for x, y in zip(a, b, strict=True)]
        distance -= length
    return line[-1]


def signal_approaches(net, node):
    """Expose one replay head per approach only if all its movements agree."""
    logic = net.find(f"tlLogic[@id='{node}']")
    if logic.get("type") != "static" or float(logic.get("offset")) != 0:
        raise ValueError("Expected the fixed, zero-offset T80 cycle")
    links = {}
    for link in net.findall(f"connection[@tl='{node}']"):
        edge = link.attrib["from"]
        if edge.startswith(":"):  # Pedestrian connections aren't vehicle heads.
            continue
        if net.find(f"edge[@id='{edge}']").get("to") != node:
            raise ValueError("Controlled lane ends at a different junction")
        links.setdefault(edge, {}).setdefault(int(link.attrib["fromLane"]), []).append(
            int(link.attrib["linkIndex"])
        )
    approaches = []
    for edge, lanes in links.items():
        indices = sorted(i for group in lanes.values() for i in group)
        phases = []
        for phase in logic.findall("phase"):
            states = {phase.attrib["state"][i] for i in indices}
            if len(states) != 1 or not states <= set("Gyr"):
                raise ValueError("Cannot represent divergent movements with one head")
            phases.append([float(phase.attrib["duration"]), states.pop()])
        approaches.append(
            {
                "edge": edge,
                "lanes": [f"{edge}_{i}" for i in sorted(lanes)],
                "links": indices,
                "phases": phases,
            }
        )
    return approaches


def geometry(net, spec):
    route = check_geometry(net, spec)
    lanes = {lane.attrib["id"]: lane for lane in net.findall("edge/lane")}
    stops = {
        k: position(lanes[v["lane"]], v["position_m"])
        for k, v in spec["mission"].items()
        if k in ("scene", "hospital")
    }
    roads = []
    for edge in net.findall("edge"):
        if edge.get("function") not in (None, "crossing"):
            continue
        for lane in edge.findall("lane"):
            kind = (
                "crossing"
                if edge.get("function")
                else ("walk" if lane.get("allow") == "pedestrian" else "road")
            )
            roads.append(
                {
                    "id": lane.attrib["id"],
                    "kind": kind,
                    "shape": points(lane),
                    "width": float(lane.get("width", "2" if kind == "walk" else "3.2")),
                }
            )
    nodes = []
    for node, side in spec["signals"].items():
        junction = net.find(f"junction[@id='{node}']")
        gate = next(
            lane
            for lane in net.findall(f"edge[@id='{side['feeder']}']/lane")
            if lane.get("allow") != "pedestrian"
        )
        exit_lane = next(
            lane
            for lane in net.findall(f"edge[@id='{side['exit']}']/lane")
            if lane.get("allow") != "pedestrian"
        )
        nodes.append(
            {
                "id": node,
                "name": side["street"],
                "center": [float(junction.get(k)) for k in ("x", "y")],
                "gate": position(gate, float(gate.get("length")) * 0.75),
                "exit": position(exit_lane, float(exit_lane.get("length")) * 0.25),
                "feeder": side["feeder"],
                "downstream": side["exit"],
                "approaches": signal_approaches(net, node),
            }
        )
    location = net.find("location")
    return {
        "projection": location.attrib["projParameter"],
        "offset": list(map(float, location.attrib["netOffset"].split(","))),
        "lanes": roads,
        "nodes": nodes,
        "stops": stops,
        "junctions": [
            points(j)
            for j in net.findall("junction")
            if j.get("shape") and j.get("type") != "internal" and len(points(j)) >= 3
        ],
        "route": [{"id": eid, "shape": points(lanes[eid + "_2"])} for eid in route],
    }


def footprints(osm, graph, source):
    # Only needed when refreshing the pinned OSM derivative.
    from pyproj import Transformer
    from shapely.geometry import LineString, Polygon

    doc = ET.parse(osm)
    projection = Transformer.from_crs("EPSG:4326", graph["projection"], always_xy=True)
    x0, y0 = graph["offset"]
    nodes = {}
    for node in doc.findall("node"):
        x, y = projection.transform(float(node.attrib["lon"]), float(node.attrib["lat"]))
        nodes[node.attrib["id"]] = (round(x + x0, 2), round(y + y0, 2))
    corridor = LineString([p for link in graph["route"] for p in link["shape"]])
    members = {m.attrib["ref"] for m in doc.findall("relation/member[@type='way']")}
    buildings = []
    for way in doc.findall("way"):
        tags = {t.attrib["k"]: t.attrib["v"] for t in way.findall("tag")}
        if tags.get("building") in (None, "no") or way.attrib["id"] in members:
            continue
        refs = [nd.attrib["ref"] for nd in way.findall("nd")]
        if len(refs) < 4 or refs[0] != refs[-1] or any(i not in nodes for i in refs):
            continue
        ring = [nodes[i] for i in refs[:-1]]
        polygon = Polygon(ring)
        if not polygon.is_valid or polygon.area < 8 or not 8 < corridor.distance(polygon) <= 155:
            continue
        buildings.append({"id": way.attrib["id"], "ring": ring})
    if not buildings:
        raise ValueError("No local footprints")
    return {
        "source": source["source"],
        "retrieved_utc": source["retrieved_utc"],
        "osm_sha256": digest(osm),
        "attribution": source["attribution"],
        "license": source["license"],
        "offset": graph["offset"],
        "projection": graph["projection"],
        "buildings": buildings,
    }


def observation():
    labels = json.loads((REGISTRY.parent / "congestion_holdout.json").read_bytes())
    source = load_sources()[labels["source_id"]]
    profile = load_profile(source.id)
    if (
        not isinstance(source, LocalReplay)
        or not profile
        or profile.mode != labels["mode"]
        or profile.roi_version != labels["roi_version"]
    ):
        raise ValueError("Missing replay review")
    data = replay_path(source, REGISTRY.parent).read_bytes()
    if not hashlib.sha256(data).hexdigest() == source.sha256 == labels["clip_sha256"]:
        raise ValueError("Changed replay")
    frames = []
    for i in range(12):
        sample = LocalReplayProvider.decode(data, i)
        if sample.replay_frame != i or not profile.pose_matches(sample.image):
            raise ValueError("Changed replay pose")
        png = io.BytesIO()
        sample.image.save(png, format="PNG")
        frames.append(base64.b64encode(png.getvalue()).decode())
    return {
        **labels,
        "frames": frames,
        "fps": 6,
        "edge": profile.edge_id,
        "roi": profile.geometry.model_dump(),
        "imageSize": profile.image_size,
        "attribution": source.attribution,
    }


def trajectory(path, step):
    frames: list[list[list[float]]] = []
    types: dict[str, str] = {}
    indices: dict[str, int] = {}
    for _, t in ET.iterparse(path):
        if t.tag != "timestep":
            continue
        if float(t.attrib["time"]) != len(frames) * step:
            raise ValueError("Non-contiguous FCD")
        frame = []
        for vehicle in t.findall("vehicle"):
            name = vehicle.attrib["id"]
            types[name] = vehicle.attrib["type"]
            idx = indices.setdefault(name, len(indices))
            frame.append([idx, *(float(vehicle.attrib[k]) for k in ("x", "y", "angle", "speed"))])
        frames.append(frame)
        t.clear()
    while frames and not frames[-1]:
        frames.pop()
    return {"frames": frames, "step": step, "fleet": list(types.values()), "ev": indices["ev"]}


def save(path, data):
    with path.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        f.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--osm", type=Path, help="Original T79 map response to refresh building footprints"
    )
    args = parser.parse_args()
    spec = json.loads((SOURCE / "manifest.json").read_bytes())
    evidence = json.loads((ROOT / "docs/v2/task-reports/T80-replay.json").read_bytes())
    clip = observation()
    if clip["clip_sha256"] != evidence["observed"]["clip_sha256"]:
        raise ValueError("T80 camera source mismatch")
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        result = run_pair(evidence["observed"]["state"], export_v2=work)
        run = result["runs"]["v2"]
        if run != evidence["simulated"]["runs"]["v2"]:
            raise ValueError("T80 replay mismatch. Check SUMO version and pinned inputs.")
        graph = geometry(ET.parse(work / "corridor.net.xml").getroot(), spec)
        trace = trajectory(work / "trace.xml", spec["demand"]["step_s"])
    OUTPUT.mkdir(exist_ok=True, parents=True)
    buildings = OUTPUT / "footprints.json"
    if args.osm:
        save(buildings, footprints(args.osm, graph, spec["map"]))
    footprint_data = json.loads(buildings.read_bytes())
    if any(graph[key] != footprint_data[key] for key in ("offset", "projection")):
        raise ValueError("Incompatible building coordinates")
    save(
        OUTPUT / "hcmc.json",
        {
            "graph": graph,
            "trace": trace,
            "camera": clip,
            "source": result["source"],
            "mode": result["mode"],
            "run": run,
            "recorded": evidence["simulated"]["completed_at"],
            "program": result["plan"]["v2"]["id"],
            "anchor": result["inputs"]["initial_edge"],
            "reviewFrame": evidence["observed"]["replay_frame"],
        },
    )
    print(
        len(footprint_data["buildings"]),
        "footprints,",
        len(trace["frames"]),
        "ticks,",
        len(trace["fleet"]),
        "vehicles",
    )


if __name__ == "__main__":
    main()
