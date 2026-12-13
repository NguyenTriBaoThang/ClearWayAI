"""Reproducible paired SUMO gate and drain experiments on the T79 corridor."""

from __future__ import annotations

import argparse
import copy
import json
import random
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from itertools import product
from pathlib import Path

from simulation.experiments.hcmc_corridor import (
    SOURCE,
    build_network,
    demand,
    digest,
    protect,
    write_xml,
)

DATA = Path(__file__).with_name("plan_clearance_episodes.json")
SPLITS = {"train": range(91001, 91037), "val": range(91101, 91111), "test": range(91201, 91211)}
ACTIONS = tuple(product((0, 24), (0, 18)))
DECISION = 8
HORIZON = 32
HISTORY = tuple(DECISION - 4.5 + i for i in range(5))
LIMITS = {"max_queue": 2, "min_storage": 0.85, "min_downstream": 0.20, "consecutive": 2}
STEP = 0.5


def program(net, spec, node, start, duration):
    """Install a gateway-reviewed cycle, then rotate its clock to align arterial green."""
    plan = {**spec["program"], "id": "T91_PLAN", "arterial_s": duration}
    protect(net, node, {**spec, "program": plan})
    logic = net.find(f"tlLogic[@id='{node}']")
    index = next(
        int(c.attrib["linkIndex"])
        for c in net.findall(f"connection[@tl='{node}']")
        if c.attrib["from"].startswith(spec["map"]["main_way"] + "#")
    )
    phases = logic.findall("phase")
    onset = next(i for i, p in enumerate(phases) if p.attrib["state"][index] == "G")
    cycle = sum(int(p.attrib["duration"]) for p in phases)
    offset = (start - sum(int(p.attrib["duration"]) for p in phases[:onset])) % cycle
    logic.set("offset", str(offset))
    return index


def scenario(spec, route, position, seed):
    rng = random.Random(seed)
    ratio = rng.choice([0.25, 0.45, 0.65, 0.8])
    count = rng.randint(12, 36)
    stock = rng.randint(2, 12)
    downstream = rng.randint(0, 12)
    delay = rng.choice([0, 4, 8])
    first = spec["map"]["route_nodes"].index(list(spec["signals"])[position])
    links = route[first - 1 : first + 2]
    fleet = demand(spec, route, "balanced", seed)
    for child in list(fleet):
        if child.tag != "vType":
            fleet.remove(child)
    for i, edge in enumerate(links):
        ET.SubElement(fleet, "route", id=edge, edges=" ".join(route[first - 1 + i :]))

    def add(name, edge, when, lane, pos):
        kind = "motorcycle" if rng.random() < ratio else "car"
        ET.SubElement(
            fleet,
            "vehicle",
            id=name,
            type=kind,
            route=edge,
            depart=str(when),
            departLane=str(lane),
            departSpeed="0",
            departPos=str(pos),
        )

    for rows, edge, prefix in [
        (stock, links[1], "queue"),
        (downstream, links[2], "down"),
        (4, links[0], "up"),
    ]:
        for j in range(rows * 3):
            add(f"{prefix}_{j}", edge, 0, 1 + j % 3, -(6 + 9 * (j // 3)))
    for j, t in enumerate(sorted(rng.sample(range(1, 80), count))):
        add(f"arrival_{j}", links[0], t * STEP, "best", "base")
    return (
        fleet,
        links,
        {
            "arrivals": count,
            "motorcycle_ratio": ratio,
            "initial_vehicles": 3 * stock,
            "downstream_vehicles": 3 * downstream,
            "upstream_vehicles": 12,
            "drain_delay_s": delay,
        },
    )


def observe(vehicles, links, capacity, types):
    readings = []
    for edge in links:
        group = [v for v in vehicles if v["lane"].startswith(edge + "_")]
        stopped = sum(float(v["speed"]) < 0.1 for v in group)
        used = sum(sum(types[v["type"]]) for v in group)
        readings.append((len(group), stopped, round(max(0, 1 - used / capacity[edge]), 6)))
    target = [v for v in vehicles if v["lane"].startswith(links[1] + "_")]
    return {
        "upstream_count": readings[0][0],
        "vehicles": readings[1][0],
        "stopped": readings[1][1],
        "storage": readings[1][2],
        "downstream_storage": readings[2][2],
        "motorcycles": sum(v["type"] == "motorcycle" for v in target),
    }


def ready(remaining, reading):
    return (
        remaining <= LIMITS["max_queue"]
        and reading["stopped"] <= LIMITS["max_queue"]
        and reading["storage"] >= LIMITS["min_storage"]
        and reading["downstream_storage"] >= LIMITS["min_downstream"]
    )


def measure(folder, links, capacity, types, signals):
    clock = [i * STEP for i in range(int((DECISION + HORIZON) / STEP) + 1)]
    for role, (index, start, duration) in signals.items():
        states = ET.parse(folder / f"{role}.xml").findall("tlsState")
        if [float(s.attrib["time"]) for s in states] != clock:
            raise ValueError("Incomplete TLS trace")
        greens = [float(s.attrib["time"]) for s in states if s.attrib["state"][index] == "G"]
        if greens != [t for t in clock if start <= t < start + duration]:
            raise ValueError(f"TLS mismatch {role}: expected {start} + {duration}, got {greens}")
    history = []
    cohort = set()
    streak = 0
    for i, frame in enumerate(ET.parse(folder / "trace.xml").findall("timestep")):
        stamp = float(frame.attrib["time"])
        if stamp != i * STEP:
            raise ValueError("Non-contiguous trace")
        if stamp < DECISION and stamp not in HISTORY:
            continue
        vehicles = [v.attrib for v in frame.findall("vehicle")]
        reading = observe(vehicles, links, capacity, types)
        if stamp < DECISION:
            history.append({"t": stamp, **reading})
            if stamp == HISTORY[-1]:
                cohort = {v["id"] for v in vehicles if v["lane"].startswith(links[1] + "_")}
                if len(history) != 5 or not cohort:
                    raise ValueError("Incomplete decision history")
            continue
        for v in vehicles:
            if v["lane"].startswith(links[2] + "_") and float(v["pos"]) >= types[v["type"]][0]:
                cohort.discard(v["id"])
        streak = streak + 1 if ready(len(cohort), reading) else 0
        if streak == LIMITS["consecutive"] or stamp == DECISION + HORIZON:
            done = streak == LIMITS["consecutive"]
            return history, {
                "status": "CLEARED" if done else "CENSORED",
                "clearance_s": stamp - DECISION if done else None,
                "observed_s": stamp - DECISION,
                "remaining": len(cohort),
                "stopped": reading["stopped"],
                "storage": reading["storage"],
                "downstream_storage": reading["downstream_storage"],
                "streak": streak,
            }
    raise ValueError("Truncated SUMO run")


def simulate(folder, base, spec, route, position, seed, sumo):
    fleet, links, settings = scenario(spec, route, position, seed)
    types = {
        v.attrib["id"]: (float(v.attrib["length"]), float(v.attrib["minGap"]))
        for v in fleet.findall("vType")
    }
    capacity = {
        edge: sum(
            float(lane.attrib["length"])
            for lane in base.findall(f"edge[@id='{edge}']/lane")
            if lane.get("allow") != "pedestrian" and int(lane.attrib["index"]) in (1, 2, 3)
        )
        for edge in links
    }
    nodes = list(spec["signals"])[position:]
    write_xml(fleet, folder / "routes.xml")
    events = ET.Element("additional")
    for role, node in zip(("gate", "drain"), nodes, strict=False):
        ET.SubElement(events, "timedEvent", type="SaveTLSStates", source=node, dest=role + ".xml")
    write_xml(events, folder / "events.xml")
    pairs = []
    shared_history = None
    for gate, extra in ACTIONS:
        net = copy.deepcopy(base)
        signals = {}
        for role, node, start, seconds in [
            ("gate", nodes[0], DECISION + gate, 36),
            ("drain", nodes[1], DECISION + settings["drain_delay_s"], 16 + extra),
        ]:
            signals[role] = (program(net, spec, node, start, seconds), start, seconds)
        if len(nodes) > 2:
            program(net, spec, nodes[2], 30, 36)
        write_xml(net, folder / "net.xml")
        result = subprocess.run(
            [
                sumo,
                "-n",
                "net.xml",
                "-r",
                "routes.xml",
                "-a",
                "events.xml",
                "--seed",
                str(seed),
                "--step-length",
                str(STEP),
                "--end",
                str(DECISION + HORIZON + STEP),
                "--no-step-log",
                "--collision.check-junctions",
                "true",
                "--collision-output",
                "collision.xml",
                "--fcd-output",
                "trace.xml",
                "--lateral-resolution",
                "0.2",
            ],
            cwd=folder,
            text=True,
            capture_output=True,
            timeout=45,
            check=True,
        )
        warnings = result.stderr.splitlines()
        if (
            any("performs emergency braking" not in line for line in warnings)
            or ET.parse(folder / "collision.xml").find("collision") is not None
        ):
            raise ValueError(f"Unsafe or invalid simulation {seed}: {result.stderr}")
        history, outcome = measure(folder, links, capacity, types, signals)
        if shared_history is not None and history != shared_history:
            raise ValueError("Paired histories differ before action")
        shared_history = history
        pairs.append(
            {
                "gate_hold_s": gate,
                "drain_extra_s": extra,
                "gate_green_s": list(signals["gate"][1:]),
                "drain_green_s": list(signals["drain"][1:]),
                "outcome": outcome,
                "emergency_brakes": len(warnings),
            }
        )
    return {
        "seed": seed,
        "scenario": f"dbp-{position}-{seed}",
        "gate_node": nodes[0],
        "drain_node": nodes[1],
        "links": links,
        "capacity_lane_m": capacity,
        "demand": settings,
        "demand_sha256": digest(folder / "routes.xml"),
        "history": shared_history,
        "plans": pairs,
    }


def collect(sumo="sumo", netconvert="netconvert", splits=SPLITS):
    spec = json.loads((SOURCE / "manifest.json").read_bytes())
    with tempfile.TemporaryDirectory() as scratch:
        folder = Path(scratch)
        route = build_network(spec, folder / "base", netconvert)
        base = ET.parse(folder / "base/corridor.net.xml").getroot()

        def run(case):
            split, seed = case
            work = folder / str(seed)
            work.mkdir()
            position = list(SPLITS).index(split)
            return {"split": split, **simulate(work, base, spec, route, position, seed, sumo)}

        cases = [(split, seed) for split, seeds in splits.items() for seed in seeds]
        with ThreadPoolExecutor(max_workers=3) as pool:
            records = list(pool.map(run, cases))
    return {
        "version": 1,
        "source": "T79_DBP_SUMO",
        "mode": "SIMULATION",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "sumo": subprocess.check_output([sumo, "--version"], text=True).splitlines()[0],
        "clock": "simulation_seconds",
        "step_s": STEP,
        "decision_s": DECISION,
        "horizon_s": HORIZON,
        "thresholds": LIMITS,
        "gateway": "SignalSafetyGateway.review_sumo_cycle",
        "scenarios": records,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DATA)
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(collect(), ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
