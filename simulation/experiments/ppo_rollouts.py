"""T104. Enumerate the small tree of audited SUMO prefixes before CPU training."""

import argparse
import hashlib
import json
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from controller.scheduler.inflow_gating import HOLD_S, RECEIVER
from controller.scheduler.joint_drain_gate import STEP_S, Action, UnsafeProgram
from controller.scheduler.rolling_gate_drain import HORIZON_S, decide
from simulation.experiments.benchmark_v2 import request
from simulation.experiments.dispatch_clearance_labels import NETWORK
from simulation.experiments.evaluate_inflow_gate import START, snapshot
from simulation.experiments.evaluate_joint_drain_gate import (
    CROSS,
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

OUTPUT = Path(__file__).with_name("ppo_rollouts.json")
ACTIONS = (Action(), Action(STEP_S), Action(0, int(HOLD_S)), Action(STEP_S, int(HOLD_S)))


@dataclass(frozen=True)
class Case:
    split: str
    seed: int
    profile: str
    cross: int
    distance: int
    topology: str = "base"
    band: str = "narrow"


def cases():
    for i, distance in enumerate((64, 120, 84, 156)):
        for j, profile in enumerate(("clear_exit", "early_discharge")):
            yield Case("train", 10401 + i * 2 + j, profile, (4, 8, 8, 4)[i], distance)
    for j, profile in enumerate(("clear_exit", "early_discharge", "busy_exit")):
        yield Case("validation", 10501 + j, profile, 6, 92)
    for i, topology in enumerate(("base", "restricted")):
        for j, profile in enumerate(("clear_exit", "early_discharge", "busy_exit")):
            yield Case("test", 10601 + i * 4 + j, profile, 5, 78, topology)
        yield Case("test", 10604 + i * 4, "clear_exit", 7, 134, topology, "wide")


def network(folder, topology):
    if topology == "base":
        return NETWORK
    if topology != "restricted":
        raise ValueError("Unknown SUMO network")
    # Hold out a shorter cross approach with only one through movement instead of two.
    target = folder / "restricted"
    for suffix in (".nod.xml", ".edg.xml", ".con.xml"):
        xml = ET.parse(NETWORK.with_suffix(suffix))
        if suffix == ".nod.xml":
            xml.find("node[@id='node_sb_in']").set("y", "-145")
        if suffix == ".con.xml":
            xml.getroot().remove(
                xml.find(f"connection[@from='{CROSS}'][@to='edge_b_to_nb'][@fromLane='1']")
            )
        xml.write(target.with_suffix(suffix))
    return target


def collect(case):
    with tempfile.TemporaryDirectory() as directory:
        source = network(Path(directory), case.topology)
        with isolated_network("netconvert", source) as (work, tree):
            return branches(case, work, tree)


def branches(case, work, tree):
    network_hash = hashlib.sha256(ET.tostring(tree.getroot())).hexdigest()
    lengths = {lane.get("id"): float(lane.get("length")) for lane in tree.findall("edge/lane")}
    arrivals = BOUNDS[case.band]
    boundary = START + 10 if case.profile == "early_discharge" else START
    demand_hashes = {}
    expected_side = 7 + case.cross
    expected = expected_side + 1 + (0 if case.profile == "clear_exit" else 24)

    def demand(folder, net, scenario, *, clear_exit):
        write_demand(folder, net, scenario, clear_exit=clear_exit)
        path = folder / "routes.xml"
        root = ET.parse(path)
        for i in range(case.cross, 8):
            root.getroot().remove(root.find(f"vehicle[@id='cross{i}']"))
        root.find("vehicle[@id='ambulance']").set(
            "departPos", str(lengths[RECEIVER + "_1"] - case.distance)
        )
        root.write(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if demand_hashes.setdefault(scenario, digest) != digest:
            raise UnsafeProgram("DEMAND_CHANGED")

    def run(gate, extra, until, scenario="observed", timeout=90):
        return simulate(
            work,
            "sumo",
            tree,
            case.seed,
            case.profile,
            gate,
            extra,
            scenario,
            until,
            timeout,
            demand_writer=demand,
        )

    initial = {}
    nodes = {}

    def visit(path, now, gate, extra, previous):
        current = run(gate, extra, now)
        if previous:
            verify_prefix(previous, current)
        trace, _ = current
        before = trip_delays(work)
        if not path:
            initial.update(before)
        fleet = ET.parse(work / "routes.xml")
        grant = (
            snapshot(trace, tree, require_grant=False) if now == START else {"action": "NOMINAL"}
        )
        window = observation(trace, now, grant, now <= boundary + extra, lengths, boundary)
        window = replace(
            window,
            pedestrian_clear=not any(
                fleet.findall(tag) for tag in ("person", "personFlow", "flow", "trip")
            ),
            priority_clear=[v.get("id") for v in fleet.findall("vehicle") if v.get("type") != "car"]
            == ["ambulance"],
        )

        def project(plan, scenario, remaining):
            hold, extension = gate + plan.defer_turn_s, extra + plan.extend_drain_s
            forecast = run(hold, extension, now + HORIZON_S, arrivals[scenario], remaining)
            verify_prefix(current, forecast)
            return impact(
                *forecast,
                lengths,
                now,
                before,
                trip_delays(work, expected),
                arrivals[scenario],
                rejoin_time(case.profile, hold, extension),
                expected_side=expected_side,
            )

        prefix, log = decide(window, "rolling", extra, project)
        if log["fallback"] == "STOP_REPLAY":
            raise UnsafeProgram("UNREVIEWED_FALLBACK")
        permitted = {0}
        if prefix is not None:
            for row in log["candidates"]:
                if not row["rejected"]:
                    plan = Action(**row["plan"])
                    first = Action(
                        0 if now < boundary else min(STEP_S, plan.extend_drain_s), plan.defer_turn_s
                    )
                    permitted.add(ACTIONS.index(first))
        info = {"lengths": {RECEIVER: lengths[RECEIVER + "_1"]}}
        nodes[path] = {
            "review": log,
            "joint": ACTIONS.index(prefix or Action()),
            "reactive": int(request("B1", trace, info, boundary=now)),
            "v1": int(request("B2", trace, info, boundary=now)),
        }
        for index in sorted(permitted):
            action = ACTIONS[index]
            hold, extension = gate + action.defer_turn_s, extra + action.extend_drain_s
            child = path + str(index)
            if now < boundary or (action.extend_drain_s and extension < 2 * STEP_S):
                visit(child, max(boundary, now + STEP_S), hold, extension, current)
                continue
            final = run(hold, extension, END)
            verify_prefix(current, final)
            loss = trip_delays(work, expected, complete=True)
            measured = impact(
                *final,
                lengths,
                START,
                initial,
                loss,
                arrivals["observed"],
                rejoin_time(case.profile, hold, extension),
                expected_side=expected_side,
            )
            nodes[child] = {
                "metrics": {**asdict(measured), "score": measured.score()},
                "completed": len(loss),
                "gate_s": hold,
                "drain_s": extension,
            }

    visit("", START, 0, 0, None)
    return {
        **asdict(case),
        "network_sha256": network_hash,
        "demand_sha256": demand_hashes["observed"],
        "nodes": nodes,
        "status": "OK",
    }


def attempt(case):
    try:
        row = collect(case)
        print(case.seed, case.profile, len(row["nodes"]), "nodes", flush=True)
        return row
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError, ET.ParseError) as exc:
        print(case.seed, repr(exc), flush=True)
        return {**asdict(case), "status": "FAILED", "error": str(exc)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--workers", type=int, choices=(1, 2, 3, 4), default=2)
    args = parser.parse_args()
    version = subprocess.check_output(["sumo", "--version"], text=True).splitlines()[0]
    with ThreadPoolExecutor(args.workers) as pool:
        rows = list(pool.map(attempt, cases()))
    data = {"mode": "ISOLATED_SUMO", "version": version, "cases": rows}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(data, sort_keys=True, allow_nan=False) + "\n", encoding="utf8", newline="\n"
    )
    if any(row["status"] != "OK" for row in rows):
        raise SystemExit("Incomplete SUMO tree. See failed cases in the log.")


if __name__ == "__main__":
    main()
