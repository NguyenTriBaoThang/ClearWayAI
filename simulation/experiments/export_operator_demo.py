"""Rebuild the offline T84 recording from reviewed T83 trials and the T81 camera fixture."""

import json
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from itertools import pairwise
from pathlib import Path

from controller.routing.gis_router import HCMCRoadGraph
from controller.vms.network_advisory import AdvisoryPublisher
from simulation.experiments import benchmark_v2 as bench
from simulation.experiments.benchmark_report import trials
from simulation.experiments.evaluate_joint_drain_gate import SIDE_LANES
from simulation.experiments.export_hcmc_twin import observation

EVIDENCE = bench.ROOT / "docs/v2/task-reports/T83"
OUTPUT = bench.ROOT / "apps/web/public/demo/recording.js"
CASE, SEED = "medium", 84
PREFIX = "window.clearwayRecording = "


def mission(graph):
    nodes = [graph.nodes[k] for k in ("n_ntmk_cmt8", "n_3t2_ltk", "n_choray")]
    legs = [
        graph.compute_route(a.lat, a.lon, b.lat, b.lon, route_version=i + 1)
        for i, (a, b) in enumerate(pairwise(nodes))
    ]
    return {
        "points": [[n.lat, n.lon] for n in nodes],
        "edges": [leg.edge_ids for leg in legs],
        "path": " ".join(edge for leg in legs for edge in leg.sumo_edge_ids),
        "attribution": legs[0].attribution,
        "source": legs[0].route_source,
    }


def advisory(graph, route, decision):
    # T76 zone-local mock for the bounded B service only. No network transport.
    start = decision["decision_s"] + bench.STEP
    end = bench.BOUNDARY + decision["drain_s"]
    if not decision["drain_s"] or decision["grant"]["action"] != "DEFER_TURN":
        raise ValueError("Expected a reviewed discharge and gate")
    edge, successor = route["edges"][0]
    publisher = AdvisoryPublisher()
    publisher.publish(
        {
            "mission_id": "T84-084",
            "route_version": 1,
            "as_of": start,
            "status": "TRACKING",
            "mode": "SIMULATION",
            "evidence_source": "SUMO",
            "route_edges": route["edges"][0],
            "inflow_gate": {"action": "NOMINAL"},
            "edges": [
                {
                    "edge_id": edge,
                    "state": "ACTIVE",
                    "reservation": {"signal_id": "node_b", "expires_at": end},
                    "downstream": {"to_edge": successor},
                }
            ],
        },
        graph,
        {},
        end,
        {"node_b"},
    )
    (message,) = publisher.snapshot({"node_b"}, start, graph, None)["events"]
    if publisher.snapshot({"node_b"}, end, graph, None)["events"]:
        raise ValueError("Advisory failed to expire")
    return message


def pack_frames(tree, trace, states):
    junction = tree.find("junction[@id='node_a']")
    x0, y0 = (float(junction.get(axis)) for axis in ("x", "y"))
    # One protected arterial movement per node, then the controlled A turn.
    pairs = [
        ("edge_west_to_a", bench.RECEIVER),
        (bench.RECEIVER, bench.AFTER),
        (bench.AFTER, "edge_c_to_d"),
        ("edge_c_to_d", "edge_d_to_east"),
        (bench.FEEDER, bench.RECEIVER),
    ]
    lights = []
    for origin, dest in pairs:
        c = tree.find(f"connection[@from='{origin}'][@to='{dest}'][@fromLane='0']")
        lights.append((c.get("tl"), int(c.get("linkIndex"))))
    frames = []
    for t, vehicles in trace.items():
        if t < bench.DISPATCH:
            continue
        signals = "".join(states[node][t][index] for node, index in lights)
        queue = sum(v["lane"] in SIDE_LANES and float(v["speed"]) < 0.1 for v in vehicles.values())
        cars = []
        ev = None
        for key, v in vehicles.items():
            xy = [round(float(v["x"]) - x0, 1), round(float(v["y"]) - y0, 1)]
            if key == "ev0":
                ev = xy
            else:
                cars.extend(xy)
        frames.append([signals, queue, ev, cars])
    return frames


def export():
    manifest, index = trials(EVIDENCE)
    graph = HCMCRoadGraph()
    route = mission(graph)
    clip = observation()
    pinned = json.loads((bench.ROOT / "apps/web/public/twin/hcmc.json").read_bytes())["camera"]
    if json.loads(json.dumps(clip)) != pinned:
        raise ValueError("Replay differs from the T81 fixture")
    recording = {
        "version": 1,
        "scenario": CASE,
        "seed": SEED,
        "source": "T83",
        "mode": manifest["mode"],
        "recorded": manifest["started_utc"],
        "step": bench.STEP,
        "start": bench.DISPATCH,
        "route": route,
        "camera": clip,
        "runs": {},
    }
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        tree = bench.build(work)
        version = subprocess.check_output(["sumo", "--version"], text=True).splitlines()[0]
        if (
            version != manifest["sumo"]
            or bench.digest(ET.tostring(tree.getroot())) != manifest["network_sha256"]
        ):
            raise ValueError("SUMO network or version changed")
        info = bench.demand(work, tree, CASE, SEED)
        recording["demand"] = info["demand_sha256"]
        links = {
            c.get("fromLane"): int(c.get("linkIndex"))
            for c in tree.findall("connection")
            if c.get("from") == bench.RECEIVER and c.get("to") == bench.AFTER
        }
        past, states, _ = bench.simulate(work, tree, SEED, 0, 0, bench.END)
        for policy in ("B2", "B4"):
            row = index[CASE, SEED, policy]
            if row["status"] != "OK" or row["input"] != info:
                raise ValueError("Unmatched benchmark inputs")
            decision = bench.decide(policy, CASE, past, states, tree, info, links)
            decision.pop("compute_ms")
            if decision != {k: v for k, v in row["decision"].items() if k != "compute_ms"}:
                raise ValueError("Policy no longer matches T83")
            trace, actual, warnings = bench.simulate(
                work, tree, SEED, decision["gate_s"], decision["drain_s"], bench.END
            )
            bench.check_prefix(past, trace, decision["decision_s"])
            metrics, raw = bench.measure(
                work, trace, actual, states, CASE, info, links, bench.DISPATCH
            )
            ev = raw["evs"]["ev0"]
            if (
                warnings
                or metrics["safety_violations"]
                or raw != row["raw"]
                or any(row["metrics"][k] != v for k, v in metrics.items())
                or ev["path"] != [route["path"]]
            ):
                raise ValueError("Realized trajectories failed T83 outcome checks")
            frames = pack_frames(tree, trace, actual)
            last = max(t for t, vehicles in trace.items() if vehicles) + bench.STEP
            recording["runs"][policy] = {
                "ev": ev,
                "decision": decision,
                "metrics": metrics,
                "frames": frames,
                "clear": last,
            }
        recording["advisory"] = advisory(graph, route, recording["runs"]["B4"]["decision"])
    return recording


if __name__ == "__main__":
    result = export()
    OUTPUT.parent.mkdir(exist_ok=True, parents=True)
    OUTPUT.write_text(
        PREFIX
        + json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        + ";\n",
        encoding="utf8",
    )
    print(f"{OUTPUT.name} · seed {SEED} · {len(result['runs']['B4']['frames'])} paired frames")
