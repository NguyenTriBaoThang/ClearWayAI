"""Rolling, matched-demand SUMO experiment for the T75 joint controller."""

import argparse
import hashlib
import json
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from dataclasses import asdict
from functools import partial
from pathlib import Path

from controller.scheduler.inflow_gating import A_STAGES, FEEDER, MAX_WAIT_S, RECEIVER
from controller.scheduler.joint_drain_gate import (
    HORIZON_S,
    STEP_S,
    Costs,
    Projection,
    UnsafeProgram,
    Window,
    choose,
)
from controller.scheduler.link_storage import fixture
from simulation.experiments.calibrate_link_storage import FLEET, ROOT
from simulation.experiments.dispatch_clearance_labels import NETWORK
from simulation.experiments.evaluate_inflow_gate import (
    AFTER,
    END,
    START,
    STEP,
    audit_trace,
    install_program,
    routes,
    snapshot,
)

CROSS = "edge_sb_to_b"
SIDE_LANES = (FEEDER + "_0", FEEDER + "_1", CROSS + "_0", CROSS + "_1")
MAX_RED_S = 100
ARRIVAL = {"early_platoon": 60, "observed": 65, "late_platoon": 70}


def b_stages(extra, profile):
    # All variants join the same next cycle. The two affected approaches receive service in order.
    if extra not in (0, STEP_S, 2 * STEP_S):
        raise ValueError("Unsupported downstream split")
    if profile == "early_discharge":
        return (
            (RECEIVER, 10),
            ("edge_nb_to_b", 19),
            (RECEIVER, 10 + extra),
            (CROSS, 22 - extra),
            ("edge_c_to_b", 14),
        )
    if profile in {"busy_exit", "clear_exit"}:
        return (
            ("edge_nb_to_b", 26),
            (RECEIVER, 10 + extra),
            (CROSS, 32 - extra),
            ("edge_c_to_b", 14),
        )
    raise ValueError("Unknown downstream program")


def check_max_red(phases):
    for i in range(len(phases[0][1])):
        elapsed = 0.0
        for duration, state in phases * 2:
            elapsed = elapsed + duration if state[i] == "r" else 0.0
            if elapsed > MAX_RED_S:
                raise ValueError("Protected program exceeds maximum red")


def write_demand(work, tree, scenario, *, clear_exit=False):
    routes(work, tree)
    demand = ET.parse(work / "routes.xml").getroot()
    if clear_exit:
        # The same downstream split with no initial queue. Keep the EV and both side platoons.
        for v in demand.findall("vehicle[@route='stock']"):
            demand.remove(v)
    ambulance = ET.parse(ROOT / FLEET).find("vType[@id='emergency_ambulance']")
    if ambulance is None:
        raise ValueError("Missing emergency fleet definition")
    demand.insert(0, ambulance)
    cross = ET.Element("route", id="cross", edges=CROSS + " edge_b_to_nb")
    demand.insert(2, cross)

    def add(key, kind, route, t, edge, distance, lane=0):
        length = float(tree.find(f"edge[@id='{edge}']/lane").attrib["length"])
        ET.SubElement(
            demand,
            "vehicle",
            id=key,
            type=kind,
            route=route,
            depart=str(t),
            departPos=str(length - distance),
            departLane=str(lane),
            departSpeed="0",
        )

    # The simulated EV enters the measured corridor downstream of A after dispatch.
    add("ambulance", "emergency_ambulance", "stock", 44, RECEIVER, 64, lane=1)
    arrival = ARRIVAL[scenario] if isinstance(scenario, str) else scenario
    for i in range(8):
        add(f"cross{i}", "car", "cross", arrival, CROSS, 5 + 7 * i)
    ET.ElementTree(demand).write(work / "routes.xml")


def simulate(
    work,
    sumo,
    tree,
    seed,
    profile,
    gate_s,
    extra_s,
    scenario,
    until,
    timeout=None,
    *,
    demand_writer=write_demand,
):
    try:
        # Both fixture cycles exceed 100 s. Never repeat a one-off intervention on a long replay.
        cycles = max(2, 1 + int(until // 100))
        a = install_program(tree, "node_a", A_STAGES * cycles, gate_s)
        b = install_program(
            tree, "node_b", b_stages(extra_s, profile) + b_stages(0, profile) * (cycles - 1)
        )
        for schedule in (a, b):
            check_max_red(schedule)
    except ValueError as exc:
        raise UnsafeProgram(str(exc)) from exc
    tree.write(work / "case.net.xml")
    demand_writer(work, tree, scenario, clear_exit=profile == "clear_exit")
    try:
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
                str(until),
                "--time-to-teleport",
                "-1",
                "--fcd-output",
                "fcd.xml",
                "--tripinfo-output",
                "trips.xml",
                "--tripinfo-output.write-unfinished",
                "--collision-output",
                "collisions.xml",
                "--no-step-log",
            ],
            cwd=work,
            check=True,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError("SUMO rollout exceeded its budget") from exc
    if ET.parse(work / "collisions.xml").find("collision") is not None:
        raise UnsafeProgram("SIMULATED_COLLISION")
    states = [audit_trace(work / name, plan, until) for name, plan in (("a", a), ("b", b))]
    trace = {
        float(step.attrib["time"]): {v.attrib["id"]: v.attrib for v in step}
        for step in ET.parse(work / "fcd.xml").getroot()
    }
    if trace.keys() != states[0].keys():
        raise ValueError("Incomplete vehicle trace")
    return trace, states


def side_observations(vehicles, waits):
    queues = dict.fromkeys(SIDE_LANES, 0)
    spill = set()
    longest = 0.0
    for key, v in vehicles.items():
        lane = v["lane"]
        if lane in queues and float(v["speed"]) < 0.1:
            queues[lane] += 1
            waits[key] = waits.get(key, 0.0) + STEP
            longest = max(longest, waits[key])
            # The rear of a stopped car occupies the first queued-car pitch at the entrance.
            if float(v["pos"]) - 4.6 <= fixture().pitch_cm["car"] / 100:
                spill.add(lane)
    return queues, len(spill), longest


def measure(trace, states, start, gate_s, extra_s, drain_boundary, lengths):
    ev = civilian = spill = excess = 0.0
    switches = 0
    waits: dict[str, float] = {}
    veto = None
    for t, vehicles in trace.items():
        queues, blocked, longest = side_observations(vehicles, waits)
        if t < start:
            continue
        if longest > MAX_WAIT_S:
            veto = "PREDICTED_SIDE_WAIT"
        if any(n * fixture().pitch_cm["car"] > 100 * lengths[lane] for lane, n in queues.items()):
            veto = "PREDICTED_SIDE_STORAGE"
        for v in vehicles.values():
            if float(v["speed"]) < 0.1:
                if v["type"] == "emergency_ambulance":
                    ev += STEP
                else:
                    civilian += STEP
        spill += blocked * STEP
        excess += STEP * sum(
            begin + 3 <= t < begin + hold
            for begin, hold in ((START, gate_s), (drain_boundary, extra_s))
        )
        switches += sum(log[t] != log[t - STEP] for log in states)
    return Projection(Costs(ev, civilian, spill, excess, switches), veto)


def observation(trace, now, gate, drain_available, lengths, drain_boundary):
    stamp = now - STEP
    model = fixture()
    current = trace[stamp]
    waits: dict[str, float] = {}
    for vehicles in trace.values():
        side_observations(vehicles, waits)
    at_cross = [(k, v) for k, v in current.items() if v["lane"].startswith(CROSS + "_")]
    # Every feeder vehicle is a car in this fixture. All B arrivals use B→C.
    free = []
    for lane in model.lengths_cm[AFTER]:
        here = [v for v in current.values() if v["lane"] == lane]
        entries = [
            max(0, float(v["pos"]) - (6.5 if v["type"] == "emergency_ambulance" else 4.6))
            for v in here
        ]
        stock = sum(model.pitch_cm[v["type"]] / 100 for v in here)
        free.append(min([lengths[lane] - stock, *entries]))
    approaching = [
        v
        for v in current.values()
        if v["lane"].startswith((RECEIVER + "_", ":node_a_", ":node_b_"))
    ]
    # Reserve all of the observed incoming stock and all seven scheduled feeder/EV arrivals again.
    bound = (
        sum(model.pitch_cm[v["type"]] / 100 for v in approaching)
        + (6 * model.pitch_cm["car"] + model.pitch_cm["emergency_ambulance"]) / 100
    )
    capacity = int(
        100 * min(lengths[lane] for lane in model.lengths_cm[CROSS]) // model.pitch_cm["car"]
    )
    return Window(
        now=now,
        observed_at=stamp,
        gate_decision=gate,
        drain_at_boundary=drain_available,
        receiving_free_m=min(free),
        admission_upper_m=bound,
        side_oldest_s=max((waits.get(k, 0.0) for k, _ in at_cross), default=0.0),
        side_queue_upper=len(at_cross) + 8,
        side_storage=capacity,
        pedestrian_clear=True,
        priority_clear=True,
        nominal_reviewed=True,
        remaining_nominal_green_s=max(0, drain_boundary - now),
    )


def episode(work, sumo, tree, seed, policy, profile):
    gate_s = extra_s = 0
    logs = []
    drain_boundary = START + (10 if profile == "early_discharge" else 0)
    lengths = {
        lane.attrib["id"]: float(lane.attrib["length"]) for lane in tree.findall("edge/lane")
    }

    def project(gate_s, extra_s, now, past, action, scenario, remaining):
        gate = gate_s + action.defer_turn_s
        drain = extra_s + action.extend_drain_s
        future, signals = simulate(
            work, sumo, tree, seed, profile, gate, drain, scenario, now + HORIZON_S, remaining
        )
        if any(future[t] != vs for t, vs in past.items()):
            raise ValueError("Forecast changed observed history")
        return measure(future, signals, now, gate, drain, drain_boundary, lengths)

    for now in (START, drain_boundary + STEP_S):
        past, _ = simulate(work, sumo, tree, seed, profile, gate_s, extra_s, "observed", now)
        grant = snapshot(past, tree, require_grant=False) if now == START else {"action": "NOMINAL"}
        window = observation(
            past,
            now,
            grant,
            now == START or now == drain_boundary + extra_s,
            lengths,
            drain_boundary,
        )
        action, log = choose(window, policy, partial(project, gate_s, extra_s, now, past))
        log["observation"] = asdict(window)
        logs.append(log)
        if action is not None:
            gate_s += action.defer_turn_s
            extra_s += action.extend_drain_s
    trace, states = simulate(work, sumo, tree, seed, profile, gate_s, extra_s, "observed", END)
    result = measure(trace, states, START, gate_s, extra_s, drain_boundary, lengths)
    inserted = set().union(*(set(vs) for vs in trace.values()))
    if len(inserted) != 40 or "ambulance" not in inserted:
        raise ValueError("Incomplete realized demand")
    trips = {t.attrib["id"]: t.attrib for t in ET.parse(work / "trips.xml").iter("tripinfo")}
    if trips.keys() != inserted:
        raise ValueError("Incomplete trip delay records")
    return {
        "seed": seed,
        "profile": profile,
        "demand_sha256": hashlib.sha256((work / "routes.xml").read_bytes()).hexdigest(),
        "tripinfo": {
            "inserted": len(trips),
            "finished": sum(float(t["arrival"]) >= 0 for t in trips.values()),
            "ev_time_loss_s": float(trips["ambulance"]["timeLoss"]),
            "civilian_time_loss_s": round(
                sum(float(t["timeLoss"]) for k, t in trips.items() if k != "ambulance"), 2
            ),
            "departure_delay_s": sum(float(t["departDelay"]) for t in trips.values()),
        },
        "policy": policy,
        "decisions": logs,
        "gate_s": gate_s,
        "extra_drain_s": extra_s,
        "measured": asdict(result.costs)
        | {"objective": result.costs.objective(), "constraint": result.veto},
    }


@contextmanager
def isolated_network(netconvert, network=NETWORK):
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        subprocess.run(
            [
                netconvert,
                "-n",
                str(network.with_suffix(".nod.xml")),
                "-e",
                str(network.with_suffix(".edg.xml")),
                "-x",
                str(network.with_suffix(".con.xml")),
                "-o",
                str(work / "net.xml"),
            ],
            check=True,
            capture_output=True,
            timeout=15,
        )
        tree = ET.parse(work / "net.xml")
        (work / "log.xml").write_text(
            '<additional><timedEvent type="SaveTLSStates" source="node_a" dest="a.xml"/><timedEvent type="SaveTLSStates" source="node_b" dest="b.xml"/></additional>'
        )
        yield work, tree


def evaluate(
    sumo,
    netconvert,
    *,
    seeds=(75, 76, 77),
    profiles=("early_discharge", "busy_exit"),
    policies=("no_gating", "fixed_gating", "joint"),
):
    with isolated_network(netconvert) as (work, tree):
        return {
            "mode": "ISOLATED_SUMO",
            "sumo_version": subprocess.check_output([sumo, "--version"], text=True).splitlines()[0],
            "from_sim_s": START,
            "until_sim_s": END,
            "step_s": STEP,
            "platoon_arrival_s": ARRIVAL,
            "runs": [
                episode(work, sumo, tree, seed, policy, profile)
                for profile in profiles
                for seed in seeds
                for policy in policies
            ],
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
