"""Paired pre-trip diversion experiment on a local extension of the T94 SUMO network."""

import argparse
import hashlib
import json
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from functools import partial
from itertools import product
from pathlib import Path

from controller.routing.gis_router import RoadEdge
from controller.scheduler.inflow_gating import FEEDER, RECEIVER
from controller.scheduler.rolling_gate_drain import HORIZON_S, decide
from controller.vms.feeder import COMPLIANCE, FeederStudy, Load, review
from simulation.experiments.dispatch_clearance_labels import NETWORK
from simulation.experiments.evaluate_inflow_gate import AFTER, START, STEP, snapshot
from simulation.experiments.evaluate_joint_drain_gate import (
    isolated_network,
    observation,
    simulate,
    write_demand,
)
from simulation.experiments.evaluate_rolling_gate_drain import (
    BOUNDS,
    END,
    impact,
    rejoin_time,
    trip_delays,
    verify_prefix,
)

OUTPUT = Path(__file__).with_name("diversion_results.json")
ENTRY = "fork_entry"
BYPASS = ["parallel_east", "parallel_exit"]
MAIN = ["edge_west_to_a", RECEIVER, AFTER]
PROFILE = "early_discharge"


def network(folder):
    base = folder / "fork"
    nodes, edges, turns = [
        ET.parse(NETWORK.with_suffix(s)) for s in (".nod.xml", ".edg.xml", ".con.xml")
    ]
    for key, x, y in [("origin", 3, -260), ("south", 1100, -200)]:
        ET.SubElement(nodes.getroot(), "node", id=key, x=str(x), y=str(y), type="priority")
    for key, start, end in [
        (ENTRY, "origin", "node_sa_in"),
        (BYPASS[0], "node_sa_in", "south"),
        (BYPASS[1], "south", "node_east_out"),
    ]:
        ET.SubElement(
            edges.getroot(),
            "edge",
            {
                "id": key,
                "speed": "13.89",
                "numLanes": "1",
                "priority": "5",
                "from": start,
                "to": end,
            },
        )
    for start, end in [(ENTRY, FEEDER), (ENTRY, BYPASS[0]), tuple(BYPASS)]:
        ET.SubElement(
            turns.getroot(),
            "connection",
            {"fromLane": "0", "toLane": "0", "from": start, "to": end},
        )
    for tree, suffix in zip(
        (nodes, edges, turns), (".nod.xml", ".edg.xml", ".con.xml"), strict=True
    ):
        tree.write(base.with_suffix(suffix))
    return base


def advisory(tree):
    links = {}
    for e in tree.findall("edge[@from]"):
        key = e.attrib["id"]
        links[key] = RoadEdge(
            key,
            0,
            key,
            key,
            e.attrib["from"],
            e.attrib["to"],
            [],
            min(float(lane.attrib["length"]) for lane in e.findall("lane")),
            lanes=len(e.findall("lane")),
        )
    turns = {(c.attrib["from"], c.attrib["to"]) for c in tree.findall("connection")}
    forbidden = set(product(links, repeat=2)) - turns
    # Before departure the isolated network is empty. Reserve for all seven feeder arrivals.
    study = FeederStudy(
        approach=ENTRY,
        feeder=FEEDER,
        parallel=BYPASS,
        destination="node_east_out",
        diversion_upper=4,
        oldest_wait_s=0,
        service_vps_lower=0.5,
        loads={
            k: Load(
                observed_at=0,
                stock=0,
                queued=0,
                arrivals_upper=7 if k == FEEDER else 0,
                storage=int(links[k].length_m // 7.5),
                exit_open=True,
                emergency_access_clear=True,
            )
            for k in [FEEDER, *BYPASS]
        },
    )
    result = review(links, forbidden, MAIN, MAIN[0], study, 0)
    if not result["allowed"]:
        raise ValueError(result["reason"])
    return result


def demand(work, tree, scenario, *, diverted, clear_exit):
    write_demand(work, tree, scenario, clear_exit=clear_exit)
    root = ET.parse(work / "routes.xml").getroot()
    turn = root.find("route[@id='turn']")
    if turn is None:
        raise ValueError("Missing feeder route")
    direct = turn.attrib["edges"]
    for key, tail in (("direct", direct), ("bypass", " ".join(BYPASS))):
        ET.SubElement(root, "route", id=key, edges=ENTRY + " " + tail)
    vehicles = root.findall("vehicle")
    for v in vehicles:
        root.remove(v)
        if v.attrib["id"] in {"turn2", "turn3", "turn4", "turn5"}:
            i = int(v.attrib["id"][-1]) - 2
            v.attrib.update(
                route="bypass" if i < diverted else "direct", depart=str(i * 2), departPos="0"
            )
    root.extend(sorted(vehicles, key=lambda v: float(v.attrib["depart"])))
    ET.ElementTree(root).write(work / "routes.xml")


def episode(work, tree, sumo, seed, pct):
    diverted = 4 * pct // 100
    lengths = {
        lane.attrib["id"]: float(lane.attrib["length"]) for lane in tree.findall("edge/lane")
    }
    run = partial(
        simulate, work, sumo, tree, seed, PROFILE, demand_writer=partial(demand, diverted=diverted)
    )
    past = run(0, 0, "observed", START)
    before = trip_delays(work)
    grant = snapshot(past[0], tree, require_grant=False)
    window = observation(past[0], START, grant, True, lengths, 53)

    def project(plan, scenario, remaining):
        arrival = BOUNDS["narrow"][scenario]
        future = run(plan.defer_turn_s, 0, arrival, START + HORIZON_S, remaining)
        verify_prefix(past, future)
        return impact(
            future[0],
            future[1],
            lengths,
            START,
            before,
            trip_delays(work, 40),
            arrival,
            rejoin_time(PROFILE, plan.defer_turn_s, 0),
            expected_side=15 - diverted,
        )

    action, log = decide(window, "fixed_gating", 0, project)
    hold = action.defer_turn_s if action else 0
    final = run(hold, 0, "observed", END)
    verify_prefix(past, final)
    losses = trip_delays(work, 40, complete=True)
    measured = impact(
        final[0],
        final[1],
        lengths,
        START,
        before,
        losses,
        65,
        rejoin_time(PROFILE, hold, 0),
        expected_side=15 - diverted,
    )
    observed = set()

    def queue(links):
        samples = []
        for vehicles in final[0].values():
            count = 0
            for key, v in vehicles.items():
                edge = v["lane"].rsplit("_", 1)[0]
                if edge == BYPASS[0]:
                    observed.add(key)
                if edge in links and float(v["speed"]) < 0.1:
                    count += 1
            samples.append(count)
        return {"peak": max(samples), "vehicle_s": sum(samples) * STEP}

    feeder = queue({ENTRY, FEEDER})
    parallel = queue(set(BYPASS))
    if len(observed) != diverted:
        raise ValueError("Diversion count differs from scenario")
    trips = ET.parse(work / "routes.xml").findall("vehicle")
    manifest = [
        (v.attrib["id"], v.attrib["type"], v.attrib["depart"], v.attrib["departPos"]) for v in trips
    ]
    return {
        "seed": seed,
        "compliance_pct": pct,
        "diverted": len(observed),
        "finished": len(losses),
        "demand_sha256": hashlib.sha256(json.dumps(manifest).encode()).hexdigest(),
        "gate_s": hold,
        "network_delay_vehicle_s": round(sum(losses.values()), 2),
        "ev_delay_s": round(losses["ambulance"], 2),
        "feeder_queue": feeder,
        "parallel_queue": parallel,
        "side_p95_wait_s": measured.side_p95_wait_s,
        "spillback_lane_s": measured.spillback_lane_s,
        "decision": log,
    }


def evaluate(seeds=(95, 96, 97), levels=COMPLIANCE):
    with (
        tempfile.TemporaryDirectory() as temp,
        isolated_network("netconvert", network(Path(temp))) as (work, tree),
    ):
        advice = advisory(tree)
        runs = [episode(work, tree, "sumo", seed, pct) for seed in seeds for pct in levels]
        if len({r["demand_sha256"] for r in runs}) != 1:
            raise ValueError("Unmatched departure demand")
        return {
            "mode": "ISOLATED_SUMO",
            "source": "SUMO",
            "sumo_version": subprocess.check_output(["sumo", "--version"], text=True).splitlines()[
                0
            ],
            "from_sim_s": 0,
            "until_sim_s": END,
            "step_s": STEP,
            "advisory": advice,
            "runs": runs,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    data = evaluate()
    args.output.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf8")
    for item in data["runs"]:
        print(
            item["seed"],
            item["compliance_pct"],
            item["gate_s"],
            item["network_delay_vehicle_s"],
            item["feeder_queue"],
        )
