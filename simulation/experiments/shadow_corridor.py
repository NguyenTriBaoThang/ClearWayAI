"""Paired SUMO experiment driven only by an aggregate congestion band."""

import json
import random
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from simulation.experiments.hcmc_corridor import (
    SOURCE,
    build_network,
    demand,
    digest,
    protect,
    replay,
    write_xml,
)

# Scenario priors, never measured flow: rows of three cars, arterial arrivals over
# 180 seconds, and candidate extra arterial green per protected cycle.
BANDS = {
    "FREE": (1, (30, 59), 2),
    "MODERATE": (3, (60, 89), 4),
    "HEAVY": (6, (90, 119), 6),
    "CRITICAL": (9, (120, 149), 8),
}
MIX = "balanced"


def seed_traffic(spec, route, state, seed):
    rows, bounds, extension = BANDS[state]
    horizon = spec["demand"]["depart_until_s"]
    rng = random.Random(seed)
    count = rng.randint(*bounds)
    times = set(rng.sample(range(horizon), count))
    vehicles = demand(spec, route, MIX, seed, arterial_times=times)
    # Keep the shared turn/through feeders single-file across all load bands.
    # Only arterial arrivals use the mixed fleet.
    for vehicle in vehicles.findall("vehicle"):
        if vehicle.attrib["id"].startswith("side_"):
            vehicle.set("type", "car")
    # Populate the approach to the first signal. Positions are synthetic and
    # independent of camera coordinates, identities, boxes or individual tracks.
    start = spec["map"]["route_nodes"].index(next(iter(spec["signals"]))) - 1
    index = next(i for i, child in enumerate(vehicles) if child.tag == "vehicle")
    vehicles.insert(index, ET.Element("route", id="approach", edges=" ".join(route[start:])))
    for i in range(rows * spec["map"]["lanes"]):
        row, lane = divmod(i, spec["map"]["lanes"])
        vehicles.insert(
            index + i + 1,
            ET.Element(
                "vehicle",
                id=f"stock_{i}",
                type="car",
                route="approach",
                depart="0",
                departSpeed="0",
                departLane=str(lane + 1),
                departPos=str(-10 * (row + 1)),
            ),
        )
    return vehicles, {
        "source": "SIMULATED_BAND_PRIOR_V1",
        "state": state,
        "initial_edge": route[start],
        "initial_cars": rows * spec["map"]["lanes"],
        "arterial_arrivals_range": list(bounds),
        "arterial_arrivals": count,
        "horizon_s": horizon,
        "extra_green_s": extension,
        "feeder_type": "car",
    }


def run_pair(state: str, seed: int = 80, *, export_v2: Path | None = None) -> dict:
    if state not in BANDS:
        raise ValueError("A reviewed load band is required")
    sumo, netconvert = shutil.which("sumo"), shutil.which("netconvert")
    if not sumo or not netconvert:
        raise FileNotFoundError("SUMO and netconvert are required")
    spec = json.loads((SOURCE / "manifest.json").read_bytes())
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        baseline = root / "baseline"
        route = build_network(spec, baseline, netconvert)
        vehicles, inputs = seed_traffic(spec, route, state, seed)
        original = spec["program"]["arterial_s"]
        proposed = original + inputs["extra_green_s"]
        v2 = root / "v2"
        v2.mkdir()
        net = ET.parse(baseline / "corridor.net.xml").getroot()
        plan = {
            **spec["program"],
            "id": "SHADOW_V2",
            "arterial_s": proposed,
            "source": "SIMULATED_BAND_PRIOR_V1",
        }
        for node in spec["signals"]:
            protect(net, node, {**spec, "program": plan})
        write_xml(net, v2 / "corridor.net.xml")
        runs = {}
        for path in (baseline, v2):
            result = replay(spec, route, path, MIX, seed, sumo, vehicles=vehicles)
            case = path / f"{MIX}_{seed}"
            # Verify actual insertion at t=0, including any SUMO insertion delays.
            trips = ET.parse(case / "trips.xml")
            stock = [t for t in trips.findall("tripinfo") if t.attrib["id"].startswith("stock_")]
            if len(stock) != inputs["initial_cars"] or any(
                float(t.attrib["depart"]) != 0
                or not t.attrib["departLane"].startswith(inputs["initial_edge"] + "_")
                for t in stock
            ):
                raise ValueError("Initial approach population mismatch")
            runs[path.name] = {**result, "network_sha256": digest(path / "corridor.net.xml")}
        if runs["baseline"]["demand_sha256"] != runs["v2"]["demand_sha256"]:
            raise ValueError("Unmatched shadow demand")
        if export_v2 is not None:
            export_v2.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(v2 / "corridor.net.xml", export_v2 / "corridor.net.xml")
            shutil.copyfile(v2 / f"{MIX}_{seed}" / "trace.xml", export_v2 / "trace.xml")
        return {
            "mode": spec["mode"],
            "source": spec["id"],
            "simulator": subprocess.check_output(
                [sumo, "--version"], text=True, timeout=10
            ).splitlines()[0],
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "time_basis": "seconds since SUMO t=0",
            "inputs": inputs,
            "plan": {
                "target": "SUMO_ONLY",
                "signal_ids": list(spec["signals"]),
                "baseline": spec["program"],
                "v2": plan,
                "gateway": "ACCEPTED",
                "inflow_gate": "WITHHELD_NO_APPROVED_FEEDER_PROGRAM",
            },
            "runs": runs,
        }
