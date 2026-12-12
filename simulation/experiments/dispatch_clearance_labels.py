"""Measure green-to-clear labels in isolated SUMO runs on the project road geometry."""

import argparse
import json
import random
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NETWORK = ROOT / "simulation/sumo/corridor_4node"
INBOUND, OUTBOUND = "edge_west_to_a", "edge_a_to_b"
PLAN = "NODE_A_EB_THROUGH_90S"
LENGTH = {"car": 5.0, "motorcycle": 2.2}


def run_episode(sumo, folder, seed, lengths):
    rng = random.Random(seed)
    fleet = [rng.choice(["motorcycle", "motorcycle", "car"]) for _ in range(rng.randint(2, 14))]
    routes = ET.Element("routes")
    for kind, length in LENGTH.items():
        ET.SubElement(routes, "vType", id=kind, length=str(length), sigma="0.5")
    ET.SubElement(routes, "route", id="east", edges=f"{INBOUND} {OUTBOUND}")
    for i, kind in enumerate(fleet):
        ET.SubElement(
            routes, "vehicle", id=f"v{i}", type=kind, route="east", depart=str(i), departLane="0"
        )
    ET.ElementTree(routes).write(folder / "trip.xml")
    subprocess.run(
        [
            sumo,
            "-n",
            "net.xml",
            "-r",
            "trip.xml",
            "-a",
            "events.xml",
            "--seed",
            str(seed),
            "--step-length",
            "0.5",
            "--end",
            "130",
            "--fcd-output",
            "fcd.xml",
            "--no-step-log",
            "--duration-log.disable",
            "true",
        ],
        cwd=folder,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    states = ET.parse(folder / "tls.xml").getroot().findall("tlsState")
    green = next(float(v.attrib["time"]) for v in states if "G" in v.attrib["state"])
    snapshots = []
    cohort: set[str] = set()
    cleared: set[str] = set()
    probe_id = None
    probe = {}
    for step in ET.parse(folder / "fcd.xml").getroot().findall("timestep"):
        t = float(step.attrib["time"])
        if t < green - 5:
            continue
        vehicles = [v.attrib for v in step.findall("vehicle")]
        if green - 5 <= t < green and t.is_integer():
            queue = [
                v
                for v in vehicles
                if v["lane"].startswith(INBOUND + "_") and float(v["speed"]) < 0.1
            ]
            if len(queue) != len(fleet):
                raise ValueError("Initial cohort has not fully stopped")
            occupied = {
                e: sum(LENGTH[v["type"]] for v in vehicles if v["lane"].startswith(e + "_"))
                / sum(lengths[e])
                for e in (INBOUND, OUTBOUND)
            }
            snapshots.append(
                {
                    "queue_length_m": round(
                        max(
                            lengths[INBOUND][int(v["lane"].rsplit("_", 1)[1])]
                            - float(v["pos"])
                            + LENGTH[v["type"]]
                            for v in queue
                        ),
                        3,
                    ),
                    "queued_vehicle_count": len(queue),
                    "motorcycle_ratio": fleet.count("motorcycle") / len(fleet),
                    "heavy_vehicle_count": 0,
                    "approach_occupancy": occupied[INBOUND],
                    "downstream_occupancy": occupied[OUTBOUND],
                    "hour_of_day": 8,
                    "weather": "clear",
                    "node_id": "node_a",
                    "approach_id": "EB",
                    "scenario_id": "normal",
                }
            )
            cohort = {v["id"] for v in queue}
        if t >= green:
            if t == green:
                tail = min(
                    (
                        v
                        for v in vehicles
                        if v["id"] in cohort and v["lane"].startswith(INBOUND + "_")
                    ),
                    key=lambda v: float(v["pos"]),
                )
                probe_id = tail["id"]
                lane_length = lengths[INBOUND][int(tail["lane"].rsplit("_", 1)[1])]
                probe = {
                    "remaining_m": lane_length - float(tail["pos"]),
                    "speed_kmh": 3.6 * float(tail["speed"]),
                }
            if "arrived_s" not in probe and any(
                v["id"] == probe_id and not v["lane"].startswith(INBOUND + "_") for v in vehicles
            ):
                probe["arrived_s"] = t
            cleared.update(
                v["id"]
                for v in vehicles
                if v["lane"].startswith(OUTBOUND + "_") and float(v["pos"]) >= LENGTH[v["type"]]
            )
            if cohort and cohort <= cleared:
                if len(snapshots) != 5 or t - green > 90 or "arrived_s" not in probe:
                    raise ValueError("Incomplete phase observation")
                return {
                    "seed": seed,
                    "green_s": green,
                    "last_rear_out_s": t,
                    "history": snapshots,
                    "eta_probe": probe,
                }
    raise ValueError("Right-censored clearance episode")


def collect(sumo: str, netconvert: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        net = folder / "net.xml"
        subprocess.run(
            [
                netconvert,
                "-n",
                str(NETWORK.with_suffix(".nod.xml")),
                "-e",
                str(NETWORK.with_suffix(".edg.xml")),
                "-x",
                str(NETWORK.with_suffix(".con.xml")),
                "-o",
                str(net),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        tree = ET.parse(net)
        tls = tree.find("tlLogic[@id='node_a']")
        assert tls is not None
        movements = tree.findall("connection[@tl='node_a']")
        red = "r" * (1 + max(int(c.attrib["linkIndex"]) for c in movements))
        state = list(red)
        for c in movements:
            if c.attrib["from"] == INBOUND and c.attrib["to"] == OUTBOUND:
                state[int(c.attrib["linkIndex"])] = "G"
        assert "G" in state
        original = tls.findall("phase")
        for phase in original:
            tls.remove(phase)
        ET.SubElement(tls, "phase", duration="60", state=red)
        ET.SubElement(tls, "phase", duration="90", state="".join(state))
        ET.SubElement(tls, "phase", duration="4", state="".join(state).replace("G", "y"))
        ET.SubElement(tls, "phase", duration="2", state=red)
        tls.extend(original)
        tree.write(net)
        lengths = {
            edge: [float(v.attrib["length"]) for v in tree.findall(f"edge[@id='{edge}']/lane")]
            for edge in (INBOUND, OUTBOUND)
        }
        (folder / "events.xml").write_text(
            '<additional><timedEvent type="SaveTLSStates" source="node_a" dest="tls.xml"/></additional>'
        )
        episodes = [run_episode(sumo, folder, seed, lengths) for seed in range(101, 141)]
        return {
            "source": "SUMO",
            "plan_id": PLAN,
            "sumo_version": subprocess.check_output([sumo, "--version"], text=True).splitlines()[0],
            "clock": "simulation seconds",
            "step_s": 0.5,
            "calibration_seeds": [101, 124],
            "test_seeds": [125, 140],
            "episodes": episodes,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sumo", default="sumo")
    parser.add_argument("--netconvert", default="netconvert")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(collect(args.sumo, args.netconvert), indent=2) + "\n",
        encoding="utf-8",
    )
