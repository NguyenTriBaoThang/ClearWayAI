"""T94 paired SUMO rollouts. Reconstruct each prefix and audit the executed schedules."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import asdict, replace
from pathlib import Path

from controller.scheduler.inflow_gating import ALL_RED_S, MAX_WAIT_S, YELLOW_S
from controller.scheduler.joint_drain_gate import STEP_S, UnsafeProgram
from controller.scheduler.link_storage import fixture
from controller.scheduler.rolling_gate_drain import HORIZON_S, POLICIES, Impact, decide
from simulation.experiments.evaluate_inflow_gate import AFTER, START, STEP, snapshot
from simulation.experiments.evaluate_joint_drain_gate import (
    ARRIVAL,
    CROSS,
    SIDE_LANES,
    b_stages,
    isolated_network,
    observation,
    side_observations,
    simulate,
)

END = 720
PROFILES = ("clear_exit", "early_discharge", "busy_exit")
BOUNDS = {"narrow": {"early_platoon": 64, "late_platoon": 66, "observed": 65}, "wide": ARRIVAL}
OUTPUT = Path(__file__).with_name("rolling_gate_drain_results.json")


def trip_delays(work, expected=None, *, complete=False):
    trips = {v.attrib["id"]: v.attrib for v in ET.parse(work / "trips.xml").iter("tripinfo")}
    if expected is not None and (len(trips) != expected or "ambulance" not in trips):
        raise UnsafeProgram("MISSING_TRIPS")
    losses = {}
    for key, trip in trips.items():
        if complete and float(trip["arrival"]) < 0:
            raise UnsafeProgram("UNFINISHED_TRIP")
        delay, loss = float(trip["departDelay"]), float(trip["timeLoss"])
        if not all(math.isfinite(x) and x >= 0 for x in (delay, loss)):
            raise UnsafeProgram("UNKNOWN_DELAY")
        losses[key] = delay + loss
    return losses


def impact(trace, states, lengths, now, past_loss, loss, arrival, rejoin, *, expected_side=15):
    """Charge new time loss. Preserve the wait accumulated before this boundary for fairness."""
    waits: dict[str, float] = {}
    spill = 0.0
    changes = 0
    last_side = 0.0
    storage = fixture()
    for t, vehicles in trace.items():
        occupied: dict[str, int] = {}
        for key, v in vehicles.items():
            lane = v["lane"]
            if lane in SIDE_LANES:
                waits.setdefault(key, 0.0)
                last_side = t + STEP
            if lane in SIDE_LANES or lane.startswith(AFTER + "_"):
                occupied[lane] = occupied.get(lane, 0) + storage.pitch_cm[v["type"]]
        _, blocked, longest = side_observations(vehicles, waits)
        if t < now:
            continue
        if longest > MAX_WAIT_S:
            raise UnsafeProgram("FORECAST_SIDE_WAIT")
        for lane, stock in occupied.items():
            if stock >= 100 * lengths[lane]:
                raise UnsafeProgram(
                    "FORECAST_SIDE_STORAGE" if lane in SIDE_LANES else "FORECAST_DOWNSTREAM_STORAGE"
                )
        spill += blocked * STEP
        changes += sum(log[t] != log[t - STEP] for log in states)
    if len(waits) != expected_side or last_side >= max(trace) + STEP:
        raise UnsafeProgram("INCOMPLETE_SIDE_RECOVERY")
    if not past_loss.keys() <= loss.keys():
        raise UnsafeProgram("LOST_TRIP")
    delta = {k: round(x - past_loss.get(k, 0.0), 2) for k, x in loss.items()}
    if min(delta.values()) < 0:
        raise UnsafeProgram("INCONSISTENT_DELAY")
    return Impact(
        delta.pop("ambulance"),
        round(sum(delta.values()), 2),
        sorted(waits.values())[math.ceil(0.95 * len(waits)) - 1],
        spill,
        changes,
        max(rejoin, last_side) - arrival,
    )


def rejoin_time(profile, gate, extra):
    # B trades green between adjacent stages. At the end of the cross green both clocks agree.
    if extra:
        elapsed = 0.0
        for edge, green in b_stages(extra, profile):
            elapsed += green
            if edge == CROSS:
                return elapsed
            elapsed += YELLOW_S + ALL_RED_S
        raise UnsafeProgram("MISSING_RECOVERY_PHASE")
    return START + gate


def verify_prefix(history, replay):
    old, signals = history
    trace, states = replay
    if any(trace.get(t) != vs for t, vs in old.items()) or any(
        new.get(t) != value
        for old_log, new in zip(signals, states, strict=True)
        for t, value in old_log.items()
    ):
        raise UnsafeProgram("HISTORY_CHANGED")


def episode(work, sumo, tree, seed, profile, policy, band):
    arrivals = BOUNDS[band]
    lengths = {
        lane.attrib["id"]: float(lane.attrib["length"]) for lane in tree.findall("edge/lane")
    }
    expected = 16 if profile == "clear_exit" else 40
    boundary = START + 10 if profile == "early_discharge" else START
    gate = extra = 0
    logs = []
    observed = None
    initial_loss = {}
    for now in sorted({START, boundary, boundary + STEP_S}):
        current = simulate(work, sumo, tree, seed, profile, gate, extra, "observed", now)
        if observed is not None:
            verify_prefix(observed, current)
        observed = current
        trace, _ = observed
        before = trip_delays(work)
        if now == START:
            initial_loss = before
        demand = ET.parse(work / "routes.xml")
        # This closed fleet has no pedestrian demand and only one priority vehicle.
        clear = not any(demand.findall(tag) for tag in ("person", "personFlow", "flow", "trip"))
        priority = [v.attrib["id"] for v in demand.findall("vehicle") if v.attrib["type"] != "car"]
        grant = (
            snapshot(trace, tree, require_grant=False) if now == START else {"action": "NOMINAL"}
        )
        window = observation(trace, now, grant, now <= boundary + extra, lengths, boundary)
        window = replace(window, pedestrian_clear=clear, priority_clear=priority == ["ambulance"])

        def rollout(
            plan,
            scenario,
            remaining,
            *,
            gate=gate,
            extra=extra,
            now=now,
            current=current,
            before=before,
        ):
            hold = gate + plan.defer_turn_s
            extension = extra + plan.extend_drain_s
            forecast = simulate(
                work,
                sumo,
                tree,
                seed,
                profile,
                hold,
                extension,
                arrivals[scenario],
                now + HORIZON_S,
                remaining,
            )
            verify_prefix(current, forecast)
            return impact(
                forecast[0],
                forecast[1],
                lengths,
                now,
                before,
                trip_delays(work, expected),
                arrivals[scenario],
                rejoin_time(profile, hold, extension),
            )

        action, log = decide(window, policy, extra, rollout)
        logs.append(log)
        if action is not None:
            gate += action.defer_turn_s
            extra += action.extend_drain_s
        elif log["fallback"] == "STOP_REPLAY":
            raise UnsafeProgram("UNREVIEWED_FALLBACK")
    final = simulate(work, sumo, tree, seed, profile, gate, extra, "observed", END)
    verify_prefix(observed, final)
    losses = trip_delays(work, expected, complete=True)
    measured = impact(
        final[0],
        final[1],
        lengths,
        START,
        initial_loss,
        losses,
        ARRIVAL["observed"],
        rejoin_time(profile, gate, extra),
    )
    return {
        "seed": seed,
        "band": band,
        "profile": profile,
        "policy": policy,
        "demand_sha256": hashlib.sha256((work / "routes.xml").read_bytes()).hexdigest(),
        "completed": len(losses),
        "gate_s": gate,
        "extra_drain_s": extra,
        "decisions": logs,
        "measured": {**asdict(measured), "score": measured.score()},
    }


def evaluate(
    sumo="sumo",
    netconvert="netconvert",
    *,
    seeds=(94, 95, 96),
    profiles=PROFILES,
    bands=tuple(BOUNDS),
):
    runs = []
    with isolated_network(netconvert) as (work, tree):
        for profile in profiles:
            for seed in seeds:
                group = [
                    episode(work, sumo, tree, seed, profile, policy, band)
                    for band in bands
                    for policy in POLICIES
                ]
                if len({r["demand_sha256"] for r in group}) != 1:
                    raise ValueError("Unpaired demand")
                runs.extend(group)
    return {
        "source": "SUMO",
        "mode": "ISOLATED_SUMO",
        "sumo_version": subprocess.check_output([sumo, "--version"], text=True).splitlines()[0],
        "from_sim_s": START,
        "until_sim_s": END,
        "step_s": STEP,
        "platoon_arrival_s": BOUNDS,
        "gateway": "SignalSafetyGateway.review_sumo_cycle",
        "runs": runs,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    report = evaluate()
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    for run in report["runs"]:
        print(
            run["profile"],
            run["band"],
            run["seed"],
            run["policy"],
            run["gate_s"],
            run["extra_drain_s"],
            run["measured"]["score"],
        )
