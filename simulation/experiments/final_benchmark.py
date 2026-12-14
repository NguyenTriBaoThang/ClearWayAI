"""T105 matched SUMO blocks. Reuse a realization only for byte-identical treatments."""

import argparse
import json
import math
import random
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from itertools import product
from pathlib import Path

from ai.rl.sumo_env import SumoEnv, shield
from ai.rl.train_sumo import ARTIFACTS, restore
from controller.scheduler.joint_drain_gate import STEP_S, UnsafeProgram
from controller.scheduler.rolling_gate_drain import HORIZON_S, decide
from simulation.experiments import benchmark_v2 as base
from simulation.experiments import evaluate_diversion as fork
from simulation.experiments.calibrate_link_storage import FLEET, ROOT
from simulation.experiments.evaluate_inflow_gate import AFTER, START, STEP
from simulation.experiments.evaluate_joint_drain_gate import (
    SIDE_LANES,
    isolated_network,
    observation,
)
from simulation.experiments.evaluate_rolling_gate_drain import (
    BOUNDS,
    impact,
    rejoin_time,
    trip_delays,
    verify_prefix,
)
from simulation.experiments.ppo_rollouts import OUTPUT as PPO_DATA

OUTPUT = ROOT / "docs/v2/task-reports/T105"
POLICIES = (*base.POLICIES, "B6")
MIX = {"moto30": 30, "moto55": 55, "moto80": 80}
COMPLIANCE = {"poor_compliance": 0, "full_compliance": 100}
DIVERSION = (*COMPLIANCE, "route_change")
CORE = ("clear_exit", "low", "high", *MIX, "downstream_blocked", "camera_stale", "two_ev")
SCENARIOS = (*CORE, *DIVERSION)
SEEDS = tuple(range(105001, 105011))
END = 840
MODEL = ARTIFACTS / "ppo-104.json"


@lru_cache(maxsize=1)
def frozen():
    report = json.loads((ARTIFACTS / "evaluation.json").read_bytes())
    if (
        report["selected_on_validation"] != MODEL.stem
        or base.digest(MODEL.read_bytes()) != report["models"][MODEL.stem]["sha256"]
    ):
        raise ValueError("PPO weights differ from T104")
    return restore(MODEL, 104, base.digest(PPO_DATA.read_bytes()))[0].policy


def demand(work, tree, case, seed):
    info = base.demand(work, tree, case, seed)
    path = work / "routes.xml"
    xml = ET.parse(path)
    root = xml.getroot()
    if case == "clear_exit":
        for vehicle in root.findall("vehicle[@type='car'][@route='stock']"):
            root.remove(vehicle)
        info["stock"] = 0
    # T83's stock generator has only 24 slots. Complete the requested 32 for high.
    for i in range(24, info["stock"]):
        v = ET.SubElement(root, "vehicle", root.find("vehicle[@id='stock0']").attrib.copy())
        v.attrib.update(id=f"stock{i}", departPos=str(info["lengths"][base.RECEIVER] - 4 - 7 * i))
    if case in MIX:
        # 40 civilian trips makes all three proportions exact.
        cross = ET.SubElement(root, "vehicle", root.find("vehicle[@id='cross7']").attrib.copy())
        cross.attrib.update(id="cross8", departPos=str(float(cross.get("departPos")) - 6.25))
        info["cross"] += 1
        root.insert(0, ET.parse(ROOT / FLEET).find("vType[@id='motorcycle']"))
        civilians = [v for v in root.findall("vehicle") if v.get("type") == "car"]
        for v in random.Random(seed).sample(civilians, len(civilians) * MIX[case] // 100):
            v.set("type", "motorcycle")
    if case in COMPLIANCE:
        fork.advisory(tree)
        direct = root.find("route[@id='turn']").get("edges")
        for name, tail in (("direct", direct), ("bypass", " ".join(fork.BYPASS))):
            root.insert(3, ET.Element("route", id=name, edges=f"{fork.ENTRY} {tail}"))
        for i in range(4):
            v = root.find(f"vehicle[@id='turn{i + 2}']")
            v.attrib.update(
                route="bypass" if COMPLIANCE[case] else "direct", depart=str(i * 2), departPos="0"
            )
    for vehicle in root.findall("vehicle[@route='cross']"):
        vehicle.set("depart", "65")
    root[:] = sorted(root, key=lambda x: int(x.get("depart", "-1")))
    xml.write(path)
    info.update(
        vehicles=len(root.findall("vehicle")),
        motorcycles=len(root.findall("vehicle[@type='motorcycle']")),
        diverted=len(root.findall("vehicle[@route='bypass']")),
        compliance_pct=COMPLIANCE.get(case),
        demand_sha256=base.digest(path.read_bytes() + (work / "log.xml").read_bytes()),
        network_sha256=base.digest(ET.tostring(tree.getroot())),
        warmup_s=base.DISPATCH,
        end_s=END,
        step_s=STEP,
    )
    return info


def ppo_decision(work, tree, seed, case, info, baseline):
    """Frozen actor at the same single B split as B1/B2, with T94 forecast checks."""
    policy = frozen()
    start = time.perf_counter()
    now = base.BOUNDARY
    past = {t: v for t, v in baseline[0].items() if t < now}
    phases = [{t: v for t, v in log.items() if t < now} for log in baseline[1].values()]
    lengths = {v.get("id"): float(v.get("length")) for v in tree.findall("edge/lane")}
    window = observation(past, now, {"action": "NOMINAL"}, True, lengths, now)
    stale = case == "camera_stale"
    window = replace(
        window,
        side_queue_upper=max(info["cross"], window.side_queue_upper),
        priority_clear=len(info["evs"]) == 1,
        observed_at=now - 1 if stale else now - STEP,
    )
    path = work / "routes.xml"
    original = path.read_bytes()

    def project(plan, scenario, remaining):
        if plan.extend_drain_s > STEP_S:
            raise UnsafeProgram("SINGLE_SPLIT_ONLY")
        arrival = BOUNDS["narrow"][scenario]
        routes = ET.fromstring(original)
        for v in routes.findall("vehicle[@route='cross']"):
            v.set("depart", str(arrival))
        ET.ElementTree(routes).write(path)
        try:
            trace, logs, _ = base.simulate(
                work, tree, seed, 0, plan.extend_drain_s, now + HORIZON_S, timeout=remaining
            )
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError from exc
        finally:
            path.write_bytes(original)
        verify_prefix((past, phases), (trace, list(logs.values())))
        if ET.parse(work / "collisions.xml").find("collision") is not None:
            raise UnsafeProgram("SIMULATED_COLLISION")
        loss = trip_delays(work)
        if len(loss) != info["vehicles"] or "ev0" not in loss:
            raise UnsafeProgram("MISSING_TRIPS")
        loss["ambulance"] = loss.pop("ev0")
        return impact(
            trace,
            list(logs.values()),
            lengths,
            now,
            {},
            loss,
            arrival,
            rejoin_time("early_discharge", 0, plan.extend_drain_s),
            expected_side=7 + info["cross"] - info["diverted"],
        )

    _, log = decide(window, "rolling", 0, project)
    allowed, reasons = shield(log, stale=stale)
    veto = base.drain_veto(past, info, now)
    if veto:
        allowed[1:] = False
    features = SumoEnv.features(
        {"distance": info["distance_m"], "cross": info["cross"], "band": "narrow"}, log, stale
    )
    action, _, _ = policy.select_action(features, deterministic=True, mask=allowed)
    if action not in (0, 1) or not allowed[action]:
        raise UnsafeProgram("PPO_OUTSIDE_MASK")
    return {
        "decision_s": now,
        "gate_s": 0,
        "drain_s": action * STEP_S,
        "requested": bool(action),
        "mask": allowed.tolist(),
        "veto": veto or reasons[1],
        "review": log["reason"],
        "compute_ms": (time.perf_counter() - start) * 1000,
    }


def measured(work, trace, states, baseline, case, info, links):
    metrics, raw = base.measure(work, trace, states, baseline, case, info, links, base.DISPATCH)
    waits = {}
    for frame in trace.values():
        for key, vehicle in frame.items():
            if vehicle["lane"] in SIDE_LANES:
                waits[key] = waits.get(key, 0.0) + STEP * (float(vehicle["speed"]) < 0.1)
    if len(waits) != 7 + info["cross"] - info["diverted"]:
        raise ValueError("Missing side observations")
    metrics["side_p95_wait_s"] = sorted(waits.values())[math.ceil(0.95 * len(waits)) - 1]
    metrics["ready_claims"] = raw["ready_claims"]
    metrics["false_ready_count"] = sum(
        c["false"] for ev in raw["evs"].values() for c in ev["claims"]
    )
    metrics["worst_scene_s"] = max(ev["scene"] - ev["dispatch"] for ev in raw["evs"].values())
    return metrics, raw


def block(work, tree, case, seed):
    info = demand(work, tree, case, seed)
    links = {
        c.get("fromLane"): int(c.get("linkIndex"))
        for c in tree.findall("connection")
        if c.get("from") == base.RECEIVER and c.get("to") == AFTER
    }
    baseline = base.simulate(work, tree, seed, 0, 0, END)
    cache = {}
    rows = []
    for policy in POLICIES:
        row = {"scenario": case, "policy": policy, "seed": seed, "input": info, "status": "FAILED"}
        try:
            decision = (
                ppo_decision(work, tree, seed, case, info, baseline)
                if policy == "B6"
                else base.decide(policy, case, *baseline[:2], tree, info, links)
            )
            row["decision"] = decision
            pair = (decision["gate_s"], decision["drain_s"])
            if (
                base.digest((work / "routes.xml").read_bytes() + (work / "log.xml").read_bytes())
                != info["demand_sha256"]
            ):
                raise ValueError("Modified demand")
            if pair not in cache:
                trace, states, warnings = (
                    baseline if pair == (0, 0) else base.simulate(work, tree, seed, *pair, END)
                )
                boundary = START if pair[0] else base.BOUNDARY
                base.check_prefix(baseline[0], trace, boundary)
                for node, log in states.items():
                    base.check_prefix(baseline[1][node], log, boundary)
                metrics, raw = measured(work, trace, states, baseline[1], case, info, links)
                cache[pair] = (metrics, raw, warnings, policy)
            metrics, raw, warnings, source = cache[pair]
            row.update(
                status="OK",
                metrics={**metrics, "compute_ms": decision["compute_ms"]},
                raw=raw,
                warnings=warnings,
                realization=source,
            )
        except Exception as exc:
            row["error"] = f"{type(exc).__name__}: {exc}"
        rows.append(row)
    return rows


def run_one(key):
    case, seed = key
    try:
        with tempfile.TemporaryDirectory() as tmp:
            source = fork.network(Path(tmp)) if case in COMPLIANCE else base.NETWORK
            with isolated_network("netconvert", source) as (work, tree):
                return block(work, tree, case, seed)
    except Exception as exc:
        return [
            {
                "scenario": case,
                "seed": seed,
                "policy": p,
                "status": "FAILED",
                "error": f"{type(exc).__name__}: {exc}",
            }
            for p in POLICIES
        ]


def run(folder, seeds, workers):
    frozen()
    version = subprocess.check_output(["sumo", "--version"], text=True).splitlines()[0]
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {
        "mode": "ISOLATED_SUMO",
        "sumo": version,
        "scenarios": SCENARIOS,
        "policies": POLICIES,
        "seeds": seeds,
        "expected": len(SCENARIOS) * len(seeds) * len(POLICIES),
        "ppo_sha256": base.digest(MODEL.read_bytes()),
        "horizon_s": END,
    }
    (folder / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    with (
        ProcessPoolExecutor(workers) as pool,
        (folder / "attempts.jsonl").open("w", encoding="utf8", newline="\n") as stream,
    ):
        for i, rows in enumerate(pool.map(run_one, product(SCENARIOS, seeds)), 1):
            for row in rows:
                stream.write(json.dumps(row, allow_nan=False) + "\n")
            stream.flush()
            errors = {r.get("error") for r in rows if r["status"] != "OK"}
            print(i, rows[0]["scenario"], rows[0]["seed"], errors or "OK", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    if not args.report_only:
        run(args.output, SEEDS, args.workers)
    from simulation.experiments.final_report import report

    report(args.output)


if __name__ == "__main__":
    main()
