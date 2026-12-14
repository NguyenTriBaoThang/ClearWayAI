"""T83 paired, isolated SUMO experiment. All times in the simulator are seconds."""

import argparse
import hashlib
import json
import random
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from controller.scheduler.inflow_gating import A_STAGES, FEEDER, RECEIVER
from controller.scheduler.joint_drain_gate import STEP_S, Action, Window
from controller.scheduler.link_storage import fixture
from simulation.baselines.b1_reactive import B1ReactiveController
from simulation.baselines.b3_clearway import B3ClearWayController
from simulation.experiments.benchmark_metrics import measure, readiness
from simulation.experiments.calibrate_link_storage import FLEET, ROOT
from simulation.experiments.dispatch_clearance_labels import NETWORK
from simulation.experiments.evaluate_inflow_gate import (
    AFTER,
    START,
    STEP,
    audit_trace,
    install_program,
    routes,
    snapshot,
)
from simulation.experiments.evaluate_joint_drain_gate import CROSS, b_stages, check_max_red

SCENARIOS = (
    "low",
    "medium",
    "high",
    "downstream_blocked",
    "side_road_overflow",
    "route_change",
    "camera_stale",
    "two_ev",
    "scene_near_congestion",
)
POLICIES = ("B0", "B1", "B2", "B3", "B4", "B5")
END = 420
BOUNDARY = START + 10
DISPATCH = 40
DEPART = 44
EV = "emergency_ambulance"
NODES = ("node_a", "node_b", "node_c", "node_d")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def build(work):
    subprocess.run(
        [
            "netconvert",
            "-n",
            str(NETWORK.with_suffix(".nod.xml")),
            "-e",
            str(NETWORK.with_suffix(".edg.xml")),
            "-x",
            str(NETWORK.with_suffix(".con.xml")),
            "-o",
            "base.xml",
        ],
        cwd=work,
        check=True,
        capture_output=True,
        timeout=60,
    )
    return ET.parse(work / "base.xml")


def demand(work, tree, case, seed):
    """Generate once per block. Vary the load and approach distance independently of policy."""
    rng = random.Random(seed)
    routes(work, tree)
    root = ET.parse(work / "routes.xml").getroot()
    stock, cross = {"low": (6, 3), "high": (32, 18), "side_road_overflow": (24, 36)}.get(
        case, (24, 8)
    )
    for v in root.findall("vehicle"):
        if v.get("id").startswith("stock") and int(v.get("id")[5:]) >= stock:
            root.remove(v)
    ambulance = ET.parse(ROOT / FLEET).find(f"vType[@id='{EV}']")
    for key in ("jmDriveAfterYellowTime", "jmDriveAfterRedTime"):
        ambulance.attrib.pop(key, None)
    root.insert(0, ambulance)
    root.insert(2, ET.Element("route", id="cross", edges=CROSS + " edge_b_to_nb"))
    root.insert(2, ET.Element("route", id="exit", edges=AFTER + " edge_c_to_d edge_d_to_east"))

    def length(edge):
        return float(tree.find(f"edge[@id='{edge}']/lane").get("length"))

    def vehicle(key, route, pos, t, lane, kind="car"):
        return ET.SubElement(
            root,
            "vehicle",
            id=key,
            type=kind,
            route=route,
            depart=str(t),
            departPos=str(pos),
            departLane=str(lane),
            departSpeed="0",
        )

    for i in range(cross):
        # Offer excess demand at the entrance when the lane is full.
        vehicle(f"cross{i}", "cross", max(5, length(CROSS) - 5 - 6.25 * i), 48, 0)
    if case == "downstream_blocked":
        for i in range(3):
            v = vehicle(f"block{i}", "exit", 10, 0, i)
            ET.SubElement(v, "stop", lane=f"{AFTER}_{i}", endPos="11", until="102")
    if case == "scene_near_congestion":
        for i in range(8):
            vehicle(f"queue{i}", "exit", length(AFTER) - 5 - 7 * i, 49, 1)

    distance = rng.randint(160, 250)
    for i in range(2 if case == "two_ev" else 1):
        v = vehicle(f"ev{i}", "stock", length(RECEIVER) - distance, DEPART + i * 3, 1 + i, EV)
        pos = length(AFTER) - 65 if case == "scene_near_congestion" else 110
        ET.SubElement(v, "stop", lane=f"{AFTER}_{1 + i}", endPos=str(pos), duration="10")
    root[:] = sorted(root, key=lambda e: int(e.get("depart", "-1")))
    files = {"routes.xml": root}
    log = ET.Element("additional")
    for node in NODES:
        ET.SubElement(log, "timedEvent", type="SaveTLSStates", source=node, dest=f"{node}.xml")
    if case == "route_change":
        reroute = ET.SubElement(log, "rerouter", id="divert", edges=AFTER, vTypes=EV)
        interval = ET.SubElement(reroute, "interval", begin="0", end=str(END))
        ET.SubElement(interval, "destProbReroute", id="edge_d_to_nd", probability="1")
    files["log.xml"] = log
    for name, xml in files.items():
        ET.ElementTree(xml).write(work / name)
    return {
        "demand_sha256": digest(
            (work / "routes.xml").read_bytes() + (work / "log.xml").read_bytes()
        ),
        "distance_m": distance,
        "stock": stock,
        "cross": cross,
        "vehicles": len(root.findall("vehicle")),
        "lengths": {edge: length(edge) for edge in (RECEIVER, AFTER, CROSS)},
        "evs": [v.get("id") for v in root.findall("vehicle") if v.get("type") == EV],
    }


def programs(tree, hold, drain, end):
    nominal = b_stages(0, "early_discharge")
    cycles = 1 + end // 100
    phases = {
        "node_a": install_program(tree, "node_a", A_STAGES * cycles, hold),
        "node_b": install_program(
            tree, "node_b", b_stages(drain, "early_discharge") + nominal * (cycles - 1)
        ),
    }
    for letter, inbound in (("c", AFTER), ("d", "edge_c_to_d")):
        node = "node_" + letter
        stages = (
            (inbound, 36),
            (f"edge_s{letter}_to_{letter}", 20),
            ("edge_d_to_c" if letter == "c" else "edge_east_to_d", 14),
            (f"edge_n{letter}_to_{letter}", 14),
        )
        phases[node] = install_program(tree, node, stages)
    for schedule in phases.values():
        check_max_red(schedule)
    return phases


def simulate(work, tree, seed, hold, drain, end, *, timeout=90):
    phases = programs(tree, hold, drain, end)
    tree.write(work / "run.xml")
    command = [
        "sumo",
        "-n",
        "run.xml",
        "-r",
        "routes.xml",
        "-a",
        "log.xml",
        "--seed",
        str(seed),
        "--step-length",
        str(STEP),
        "--end",
        str(end),
        "--time-to-teleport",
        "-1",
        "--no-step-log",
        "--tripinfo-output",
        "trips.xml",
        "--tripinfo-output.write-unfinished",
        "--fcd-output",
        "fcd.xml",
        "--collision-output",
        "collisions.xml",
        "--stop-output",
        "stops.xml",
        "--vehroute-output",
        "paths.xml",
        "--collision.check-junctions",
        "true",
    ]
    proc = subprocess.run(command, cwd=work, capture_output=True, text=True, timeout=timeout)
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip() or "SUMO failed")
    states = {n: audit_trace(work / n, schedule, end) for n, schedule in phases.items()}
    trace = {
        float(frame.get("time")): {v.get("id"): v.attrib for v in frame}
        for frame in ET.parse(work / "fcd.xml").getroot()
    }
    if trace.keys() != states["node_b"].keys():
        raise ValueError("Incomplete vehicle trace")
    return trace, states, proc.stderr.strip()


def check_prefix(before, after, boundary):
    if any(after.get(t) != row for t, row in before.items() if t < boundary):
        raise ValueError("Unmatched pre-decision SUMO traces")


def request(policy, trace, info, *, boundary=BOUNDARY):
    # Legacy controllers expose a request flag. Use only that flag at the protected split.
    if policy == "B0":
        return False
    if policy in ("B1", "B2"):
        ctrl = (
            B1ReactiveController() if policy == "B1" else B3ClearWayController(motorcycle_ratio=0)
        )
        for t, frame in trace.items():
            if DEPART <= t < boundary:
                active = {
                    k: {
                        "is_emergency": v["type"] == EV,
                        "x": 300 - info["lengths"][RECEIVER] + float(v["pos"]),
                        "speed": float(v["speed"]),
                        "route": "eb",
                    }
                    for k, v in frame.items()
                    if v["lane"].startswith(RECEIVER + "_")
                }
                ctrl.step(t, active, STEP)
        return "node_b" in ctrl.preempted_nodes
    # Known dispatch slot and reference speed, including the start from rest.
    eta = DEPART + info["distance_m"] / 16.67 + 16.67 / (2 * 3.5)
    return BOUNDARY <= eta < BOUNDARY + 2 * STEP_S + 3


def drain_veto(trace, info, now):
    current = trace[now - STEP]
    model = fixture()
    spaces = []
    for lane in model.lengths_cm[AFTER]:
        cm = round(100 * info["lengths"][AFTER])
        here = [v for v in current.values() if v["lane"] == lane]
        stock = sum(model.pitch_cm[v["type"]] for v in here)
        spaces.append(
            min(
                [(cm - stock) / 100]
                + [float(v["pos"]) - (6.5 if v["type"] == EV else 4.6) for v in here]
            )
        )
    upper = sum(
        model.pitch_cm[v["type"]]
        for v in current.values()
        if v["lane"].startswith((RECEIVER + "_", ":node_a_", ":node_b_", FEEDER + "_"))
    )
    upper += sum(model.pitch_cm[EV] for key in info["evs"] if key not in current)
    side = [k for k, v in current.items() if v["lane"].startswith(CROSS + "_")]
    wait = max(
        (
            sum(
                STEP
                for t, row in trace.items()
                if t < now and k in row and float(row[k]["speed"]) < 0.1
            )
            for k in side
        ),
        default=0,
    )
    storage = round(100 * info["lengths"][CROSS]) // model.pitch_cm["car"]
    window = Window(
        now,
        now - STEP,
        {},
        True,
        min(spaces),
        upper / 100,
        wait,
        info["cross"],
        storage,
        True,
        len(info["evs"]) == 1,
        True,
        BOUNDARY - now,
    )
    return window.veto(Action(STEP_S, 0))


def decide(policy, case, trace, states, tree, info, links):
    started = time.perf_counter_ns()
    now = BOUNDARY if policy in ("B1", "B2") else START
    # Never expose future SUMO frames to the policy.
    past = {t: row for t, row in trace.items() if t < now}
    wanted = request(policy, past, info)
    veto = drain_veto(past, info, now) if wanted else None
    hold = 0
    review = None
    grant = None
    if policy in ("B4", "B5"):
        grant = snapshot(past, tree, require_grant=False)
        if grant["action"] == "DEFER_TURN" and len(info["evs"]) == 1:
            hold = grant["duration_s"]
    if policy == "B5":
        stamp = now - STEP
        review = readiness(stamp, past[stamp], states["node_b"][stamp], links, case, info)
        if review and review[0] in ("BLOCKED", "PARTIAL", "UNKNOWN"):
            hold = 0
            veto = review[1]
        # Protect against late arrival outside the single authorized extension.
        latest = DEPART + info["distance_m"] / 16.67 + 16.67 / (2 * 3.5) + 2
        if latest > BOUNDARY + STEP_S:
            veto = veto or "ETA_UPPER_OUTSIDE_SERVICE"
    drain = STEP_S if wanted and not veto else 0
    return {
        "decision_s": now,
        "requested": wanted,
        "gate_s": hold,
        "drain_s": drain,
        "veto": veto,
        "readiness": review,
        "grant": grant,
        "compute_ms": (time.perf_counter_ns() - started) / 1e6,
    }


def run_block(work, tree, case, seed, end=END):
    info = demand(work, tree, case, seed)
    links = {
        c.get("fromLane"): int(c.get("linkIndex"))
        for c in tree.findall("connection")
        if c.get("from") == RECEIVER and c.get("to") == AFTER
    }
    baseline = None
    for policy in POLICIES:
        row = {"scenario": case, "seed": seed, "policy": policy, "input": info, "status": "FAILED"}
        try:
            if policy == "B0":
                baseline = simulate(work, tree, seed, 0, 0, end)
            if baseline is None:
                raise ValueError("No matched baseline trace")
            past, states, _ = baseline
            decision = decide(policy, case, past, states, tree, info, links)
            row["decision"] = decision
            realized = (
                baseline
                if policy == "B0"
                else simulate(work, tree, seed, decision["gate_s"], decision["drain_s"], end)
            )
            trace, actual, warnings = realized
            row["warnings"] = warnings
            check_prefix(past, trace, decision["decision_s"])
            if (
                digest((work / "routes.xml").read_bytes() + (work / "log.xml").read_bytes())
                != info["demand_sha256"]
            ):
                raise ValueError("Mismatched demand or diversion")
            metrics, raw = measure(work, trace, actual, states, case, info, links, DISPATCH)
            metrics["compute_ms"] = decision["compute_ms"]
            row.update(status="OK", metrics=metrics, raw=raw)
        except Exception as exc:
            row["error"] = f"{type(exc).__name__}: {exc}"
        yield row


def run(output, seeds, cases):
    if not seeds or len(set(seeds)) != len(seeds) or len(set(cases)) != len(cases):
        raise ValueError("Provide distinct seeds and scenarios")
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        tree = build(work)
        manifest = {
            "mode": "ISOLATED_SUMO",
            "started_utc": datetime.now(timezone.utc).isoformat(),
            "sumo": subprocess.check_output(["sumo", "--version"], text=True).splitlines()[0],
            "network_sha256": digest(ET.tostring(tree.getroot())),
            "scenarios": cases,
            "seeds": seeds,
            "policies": POLICIES,
            "step_s": STEP,
            "horizon_s": END,
            "source": "simulation/sumo/corridor_4node",
            "fleet": FLEET,
            "expected": len(seeds) * len(cases) * len(POLICIES),
        }
        (output / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf8"
        )
        with (output / "runs.jsonl").open("w", encoding="utf8") as log:
            for case in cases:
                for seed in seeds:
                    done = set()
                    try:
                        for row in run_block(work, tree, case, seed):
                            log.write(json.dumps(row, allow_nan=False) + "\n")
                            log.flush()
                            done.add(row["policy"])
                            if row["status"] != "OK":
                                print(case, seed, row["policy"], row["error"], flush=True)
                    except Exception as exc:
                        for policy in POLICIES:
                            if policy not in done:
                                log.write(
                                    json.dumps(
                                        {
                                            "scenario": case,
                                            "seed": seed,
                                            "policy": policy,
                                            "status": "FAILED",
                                            "error": str(exc),
                                        }
                                    )
                                    + "\n"
                                )
                    print(case, seed, "complete", flush=True)


def extend_incomplete(output):
    """Preserve the first pass. Extend whole blocks only for unfinished SUMO trips."""
    from simulation.experiments.benchmark_report import incomplete_blocks, read_rows

    manifest = json.loads((output / "manifest.json").read_bytes())
    blocks = incomplete_blocks(read_rows(output / "runs.jsonl"))
    path = output / "extended.jsonl"
    if path.exists():
        blocks -= {(r["scenario"], r["seed"]) for r in read_rows(path)}
    if not blocks:
        return
    with tempfile.TemporaryDirectory() as temp, path.open("a", encoding="utf8") as log:
        work = Path(temp)
        tree = build(work)
        version = subprocess.check_output(["sumo", "--version"], text=True).splitlines()[0]
        if (
            version != manifest["sumo"]
            or digest(ET.tostring(tree.getroot())) != manifest["network_sha256"]
        ):
            raise ValueError("SUMO version or network changed between attempts")
        for case, seed in sorted(blocks):
            for row in run_block(work, tree, case, seed, end=2 * END):
                row["horizon_s"] = 2 * END
                log.write(json.dumps(row, allow_nan=False) + "\n")
                log.flush()
            print(case, seed, "extended", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seeds", type=int, nargs="+", default=[83, 84, 85, 86, 87])
    parser.add_argument("--cases", choices=SCENARIOS, nargs="+", default=SCENARIOS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--report-only", action="store_true")
    mode.add_argument("--extend-incomplete", action="store_true")
    args = parser.parse_args()
    if not args.report_only and not args.extend_incomplete:
        if (args.output / "runs.jsonl").exists() or (args.output / "extended.jsonl").exists():
            parser.error("Choose a new output directory to preserve previous attempts")
        run(args.output, args.seeds, args.cases)
    if not args.report_only:
        extend_incomplete(args.output)
    from simulation.experiments.benchmark_report import report

    if not report(args.output):
        raise SystemExit(1)
