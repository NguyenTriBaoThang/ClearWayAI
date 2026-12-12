"""Branch a local SUMO replay at a protected service boundary and compare matched demand."""

import argparse
import json
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from itertools import product
from pathlib import Path

from ai.clearance.dispatch_prediction import PLAN
from controller.mission.dispatch_mission import DispatchMissionManagerV2, GeoCoordinate
from controller.routing.gis_router import HCMCRoadGraph
from controller.safety.signal_safety_gateway import SignalSafetyGateway
from controller.scheduler.dispatch_planner import DispatchPlanner, PlanEvent
from controller.scheduler.inflow_gating import (
    A_STAGES,
    ALL_RED_S,
    ESCAPE,
    FEEDER,
    HOLD_S,
    PROGRAM,
    RECEIVER,
    YELLOW_S,
)
from controller.scheduler.link_storage import fixture
from simulation.experiments.calibrate_link_storage import FLEET, ROOT
from simulation.experiments.dispatch_clearance_labels import NETWORK

START, END, STEP = 43, 160, 0.5
EDGE, NEXT, LAST = "e_ntmk_1", "e_3t2_1", "e_3t2_2"
AFTER = "edge_b_to_c"


def install_program(net, node, stages, hold_s=0.0):
    if not 0 <= hold_s <= HOLD_S:
        raise ValueError("Unapproved defer duration")
    tls = net.find(f"tlLogic[@id='{node}']")
    links = sorted(
        net.findall(f"connection[@tl='{node}']"), key=lambda c: int(c.attrib["linkIndex"])
    )
    if [int(c.attrib["linkIndex"]) for c in links] != list(range(len(links))):
        raise ValueError("Ambiguous link index")
    origins = [c.attrib["from"] for c in links]
    requests = sorted(
        net.findall(f"junction[@id='{node}']/request"), key=lambda r: int(r.attrib["index"])
    )
    foes = [r.attrib["foes"] for r in requests]
    phases = []
    for origin, duration in stages:
        green = "".join("G" if src == origin else "r" for src in origins)
        if "G" not in green:
            raise ValueError("Unknown protected approach")
        if hold_s and origin == FEEDER:
            turn_lanes = {
                (c.attrib["fromLane"], c.attrib["toLane"])
                for c in links
                if c.attrib["from"] == FEEDER and c.attrib["to"] == RECEIVER
            }
            if turn_lanes != {("0", "0")}:
                raise ValueError("Gate movement differs from the approved lane mapping")
            prefix = "".join(
                "r" if c.attrib["to"] == RECEIVER else color
                for c, color in zip(links, green, strict=True)
            )
            if prefix == green or not any(
                color == "G" and c.attrib["to"] == ESCAPE
                for color, c in zip(prefix, links, strict=True)
            ):
                raise ValueError("Gate would remove the escape movement")
            phases.append((hold_s, prefix))
            duration -= hold_s
            hold_s = 0
        phases.extend(
            [(duration, green), (YELLOW_S, green.replace("G", "y")), (ALL_RED_S, "r" * len(links))]
        )
    SignalSafetyGateway().review_sumo_cycle(phases, origins, foes)
    for p in tls.findall("phase"):
        tls.remove(p)
    tls.set("programID", PROGRAM if node == "node_a" else "SUMO_B_DRAIN_V1")
    for seconds, state in phases:
        ET.SubElement(tls, "phase", duration=str(seconds), state=state)
    return phases


def routes(work, net):
    root = ET.Element("routes")
    car = ET.parse(ROOT / FLEET).find("vType[@id='car']")
    if car is None:
        raise ValueError("Missing fixture vehicle definition for car")
    root.append(car)
    for name, edges in {
        "stock": f"{RECEIVER} {AFTER} edge_c_to_d edge_d_to_east",
        "turn": f"{FEEDER} {RECEIVER} {AFTER} edge_c_to_d edge_d_to_east",
        "escape": f"{FEEDER} {ESCAPE}",
    }.items():
        ET.SubElement(root, "route", id=name, edges=edges)

    def add(name, i, depart, edge, lane, distance):
        length = float(net.find(f"edge[@id='{edge}']/lane[@index='{lane}']").attrib["length"])
        ET.SubElement(
            root,
            "vehicle",
            id=f"{name}{i}",
            type="car",
            route=name,
            depart=str(depart),
            departPos=str(length - distance),
            departLane=str(lane),
            departSpeed="0",
        )

    for i in range(24):
        add("stock", i, 0, RECEIVER, 0, 4 + 7 * i)
    for i in range(6):
        add("turn", i, 22, FEEDER, 0, 4 + 7 * i)
    add("escape", 0, 25, FEEDER, 1, 6)
    ET.ElementTree(root).write(work / "routes.xml")


def run(work, sumo, tree, seed, hold_s, scenario):
    # Expand a second nominal cycle so the single authorized prefix cannot repeat within the run.
    phases = install_program(tree, "node_a", A_STAGES * 2, hold_s)
    side, drain = (19, 20) if scenario == "short_drain" else (35, 45)
    b = [
        (RECEIVER, 10),
        ("edge_sb_to_b", side),
        (RECEIVER, drain),
        ("edge_c_to_b", 14),
        ("edge_nb_to_b", 14),
    ]
    b_phases = install_program(tree, "node_b", b)
    tree.write(work / "case.net.xml")
    subprocess.run(
        [
            sumo,
            "-n",
            "case.net.xml",
            "-r",
            "routes.xml",
            "-a",
            "log.xml",
            "--seed",
            str(seed),
            "--step-length",
            str(STEP),
            "--end",
            str(END),
            "--time-to-teleport",
            "-1",
            "--fcd-output",
            "fcd.xml",
            "--no-step-log",
        ],
        cwd=work,
        check=True,
        capture_output=True,
    )
    for name, schedule in (("a", phases), ("b", b_phases)):
        audit_trace(work / name, schedule)
    trace = {
        float(s.attrib["time"]): {v.attrib["id"]: v.attrib for v in s}
        for s in ET.parse(work / "fcd.xml").getroot()
    }
    return trace


def audit_trace(path, phases, end_s=END):
    states = {
        float(s.attrib["time"]): s.attrib["state"]
        for s in ET.parse(path.with_suffix(".xml")).getroot()
    }
    # Independently compare the actual traffic-light log to every approved stage.
    end = 0
    for duration, state in phases * (1 + int(end_s / sum(d for d, _ in phases))):
        start, end = end, end + duration
        if any(actual != state for t, actual in states.items() if start <= t < end):
            raise ValueError("Observed signal diverged from gateway-reviewed schedule")
    if set(states) != {i * STEP for i in range(int(end_s / STEP))}:
        raise ValueError("Incomplete signal trace")
    return states


def snapshot(trace, tree, cancel_after=None, *, require_grant=True):
    stamp = START - STEP
    veh = trace[stamp]

    def window(edge, to):
        lanes = {}
        for lane in tree.findall(f"edge[@id='{edge}']/lane"):
            name = lane.attrib["id"]
            length = float(lane.attrib["length"])
            here = [v for v in veh.values() if v["lane"] == name]
            exits = 0
            for i in range(int((START - 40) / STEP), int(stamp / STEP)):
                prev, curr = trace[i * STEP], trace[(i + 1) * STEP]
                exits += sum(
                    v["lane"] == name
                    and k in curr
                    and curr[k]["lane"] != name
                    and not curr[k]["lane"].startswith(edge + "_")
                    for k, v in prev.items()
                )
            lanes[name] = {
                "stock": {"car": len(here)},
                "queued": {"car": sum(float(v["speed"]) < 0.1 for v in here)},
                "entry_free_m": min([length] + [max(0, float(v["pos"]) - 4.6) for v in here]),
                "arrivals_upper": {"car": 6 if edge == RECEIVER else 24},
                "previous_departures": {"car": exits},
            }
        return {
            "profile": fixture().profile,
            "to_edge": to,
            "observed_at": stamp,
            "window_s": 40,
            "coverage": "FULL",
            "exit_open": True,
            "lanes": lanes,
            "turn_batch": {
                k: ({"car": 2, "emergency_ambulance": 1} if k.endswith("_0") else {}) for k in lanes
            },
        }

    side = [
        k for k, v in veh.items() if k.startswith("turn") and v["lane"].startswith(FEEDER + "_")
    ]
    oldest = max(
        (
            sum(
                STEP
                for t, s in trace.items()
                if t <= stamp and k in s and float(s[k]["speed"]) < 0.1
            )
            for k in side
        ),
        default=0,
    )
    graph = HCMCRoadGraph()
    manager = DispatchMissionManagerV2()
    mission, _ = manager.create_mission(
        "AMB-339", GeoCoordinate(10.776889, 106.700806), GeoCoordinate(10.757766, 106.659632)
    )
    clock = mission.created_at
    planner = DispatchPlanner(graph)
    initial = planner.refresh(mission, None, clock)
    manager.update_gps(mission.mission_id, 10.77378202, 106.69186308, 40, observed_at=clock)
    downstream = {EDGE: window(RECEIVER, NEXT), NEXT: window(AFTER, LAST)}
    for obs in downstream.values():
        obs["observed_at"] = clock - STEP
    event = PlanEvent.model_validate(
        {
            "route_id": initial["route_id"],
            "route_version": 1,
            "event_seq": 1,
            "source": "SUMO",
            "ttl_s": 10,
            "transition_s": 6,
            "buffer_s": 3,
            "edges": {
                EDGE: {
                    "plan_id": PLAN,
                    "history": [{"timestamp": clock, "queue_length_m": 25}],
                    "travel_time": {"observed_at": clock, "seconds": 114, "uncertainty_s": 2},
                }
            },
            "side_queues": {
                EDGE: {
                    "observed_at": clock - STEP,
                    "queued_vehicles": len(side),
                    "storage_vehicles": int(
                        float(tree.find(f"edge[@id='{FEEDER}']/lane").attrib["length"])
                        * 100
                        / fixture().pitch_cm["car"]
                    ),
                }
            },
            "downstream": downstream,
            "inflow_gate": {
                "program_id": PROGRAM,
                "observed_at": clock - STEP,
                "service_start_at": clock,
                "phase": "WEST_ALL_RED",
                "all_red_elapsed_s": 2.5,
                "oldest_wait_s": oldest,
                "arrivals_upper": 0,
                "service_vps_lower": 0.5,
                "pedestrian_clear": True,
                "other_priority_clear": True,
                "alternate_access_open": True,
                "egress_open": True,
            },
        }
    )
    plan = planner.refresh(mission, None, clock, event)
    action = plan["inflow_gate"]
    if require_grant and action["action"] != "DEFER_TURN":
        row = next(r for r in plan["edges"] if r["edge_id"] == EDGE)
        raise ValueError(
            f"Controller declined: {action['reason']}, {row['reason']}, {row['downstream']}"
        )
    if cancel_after is not None:
        manager.cancel_mission(mission.mission_id)
        action = planner.refresh(mission, None, clock + cancel_after)["inflow_gate"]
        if action["action"] != "RELEASE" or action["duration_s"] != cancel_after:
            raise ValueError("Canceled mission retained its gate")
    return {
        "action": action["action"],
        "reason": action["reason"],
        "duration_s": action["duration_s"],
        "start_sim_s": START,
        "oldest_side_wait_s": oldest,
        "side_queue": len(side),
    }


def metrics(trace):
    counters = {
        "link_stock_vehicle_s": 0.0,
        "link_stopped_vehicle_s": 0.0,
        "side_stopped_vehicle_s": 0.0,
    }
    side_waits: dict[str, float] = {}
    for t, vehicles in trace.items():
        for key, v in vehicles.items():
            if v["lane"].startswith(FEEDER + "_") and float(v["speed"]) < 0.1:
                side_waits[key] = side_waits.get(key, 0) + STEP
        if t < START:
            continue
        for v in vehicles.values():
            link = v["lane"].rsplit("_", 1)[0]
            if link == RECEIVER:
                counters["link_stock_vehicle_s"] += STEP
                if float(v["speed"]) < 0.1:
                    counters["link_stopped_vehicle_s"] += STEP
            if link == FEEDER and float(v["speed"]) < 0.1:
                counters["side_stopped_vehicle_s"] += STEP
    counters["turns_entered"] = len(
        {
            k
            for vs in trace.values()
            for k, v in vs.items()
            if k.startswith("turn") and v["lane"].startswith(RECEIVER + "_")
        }
    )
    counters["escape_vehicles_served"] = len(
        {k for vs in trace.values() for k, v in vs.items() if v["lane"].startswith(ESCAPE + "_")}
    )
    counters["max_side_wait_s"] = max(side_waits.values(), default=0)
    counters["end_link_vehicles"] = sum(
        v["lane"].startswith(RECEIVER + "_") for v in trace[END - STEP].values()
    )
    return counters


def evaluate(sumo, netconvert):
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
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
                str(work / "net.xml"),
            ],
            check=True,
            capture_output=True,
        )
        tree = ET.parse(work / "net.xml")
        routes(work, tree)
        (work / "log.xml").write_text(
            '<additional><timedEvent type="SaveTLSStates" source="node_a" dest="a.xml"/><timedEvent type="SaveTLSStates" source="node_b" dest="b.xml"/></additional>'
        )
        results = []
        cancellation = {}
        for scenario, seed in product(("short_drain", "sustained_drain"), (74, 75, 76)):
            nominal = run(work, sumo, tree, seed, 0, scenario)
            decision = snapshot(nominal, tree)
            gated = run(work, sumo, tree, seed, decision["duration_s"], scenario)
            if scenario == "sustained_drain" and seed == 74:
                release = snapshot(nominal, tree, cancel_after=2)
                canceled = run(work, sumo, tree, seed, release["duration_s"], scenario)
                if any(gated[t] != canceled[t] for t in gated if t < START + 2):
                    raise ValueError("Cancellation changed the pre-release history")
                cancellation = {
                    "scenario": scenario,
                    "seed": seed,
                    "release": release,
                    "metrics": metrics(canceled),
                }
            if any(nominal[t] != gated[t] for t in nominal if t < START):
                raise ValueError("Branches have different pre-decision histories")
            results.append(
                {
                    "scenario": scenario,
                    "seed": seed,
                    "decision": decision,
                    "drain_only": metrics(nominal),
                    "drain_and_gate": metrics(gated),
                }
            )
        return {
            "mode": "ISOLATED_SUMO",
            "program": PROGRAM,
            "sumo_version": subprocess.check_output([sumo, "--version"], text=True).splitlines()[0],
            "from_sim_s": START,
            "until_sim_s": END,
            "step_s": STEP,
            "runs": results,
            "cancellation": cancellation,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sumo", default="sumo")
    parser.add_argument("--netconvert", default="netconvert")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = json.dumps(evaluate(args.sumo, args.netconvert), indent=2)
    if args.output:
        args.output.write_text(report + "\n", encoding="utf-8")
    else:
        print(report)
