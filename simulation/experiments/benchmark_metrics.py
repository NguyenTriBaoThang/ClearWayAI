"""Measures from realized trips and signal logs for the isolated four-node benchmark."""

import xml.etree.ElementTree as ET
from functools import lru_cache
from math import ceil
from statistics import mean
from types import SimpleNamespace

from controller.routing.gis_router import HCMCRoadGraph
from controller.scheduler.corridor_readiness import (
    ObservationHistory,
    ProtectedPhase,
    Region,
    SegmentObservation,
    assess_edge,
)
from controller.scheduler.inflow_gating import RECEIVER
from controller.scheduler.link_storage import fixture
from simulation.experiments.evaluate_inflow_gate import AFTER, LAST, NEXT, STEP
from simulation.experiments.evaluate_joint_drain_gate import SIDE_LANES

EV = "emergency_ambulance"
graph = lru_cache(maxsize=1)(HCMCRoadGraph)


def ready_inputs(frame, lane, info):
    """Local approach ROI and the actual entry clearance on the corresponding exit lane."""
    target = AFTER + "_" + lane
    length = info["lengths"][RECEIVER]
    approach = [v for v in frame.values() if v["lane"] == RECEIVER + "_" + lane and v["type"] != EV]
    pitches = fixture().pitch_cm
    queue = sum(pitches[v["type"]] for v in approach if float(v["speed"]) < 0.1) / 100
    space = min(
        [info["lengths"][AFTER]]
        + [
            float(v["pos"]) - {EV: 6.5, "motorcycle": 1.9, "car": 4.6}[v["type"]]
            for v in frame.values()
            if v["lane"] == target
        ]
    )
    occupied = sum(pitches[v["type"]] for v in approach) / 100
    return queue, min(1, occupied / length), space >= pitches[EV] / 100


def readiness(t, frame, signal, links, case, info, lane="1"):
    """Evaluate T77 for one protected lane, with full synthetic ROI or stale evidence."""
    queue, occupied, free = ready_inputs(frame, lane, info)
    green = signal[links[lane]] == "G"
    sample = SegmentObservation(
        observed_at=t,
        regions=[
            Region(
                start=0,
                end=1,
                visibility="CLEAR",
                confidence=1,
                obstruction_clear=True,
                queue_m=queue,
                occupancy=occupied,
            )
        ],
        phase=ProtectedPhase(
            signal_id="node_b",
            program_id="SUMO_B_DRAIN_V1",
            from_edge=RECEIVER,
            to_edge=AFTER,
            protected_green=green,
            conflicts_red=green,
            pedestrian_clear=True,
            valid_until=t + 1,
        ),
    )
    event = SimpleNamespace(
        source="SUMO",
        inflow_gate=None,
        edges={NEXT: SimpleNamespace(camera_id="stale_fixture")} if case == "camera_stale" else {},
        downstream={NEXT: SimpleNamespace(turn_batch={AFTER + "_" + lane: {EV: 1}})},
    )
    prediction = {"status": "UPCOMING", "sumo_edge_id": RECEIVER, "sumo_signal_id": "node_b"}
    turn = {
        "from_sumo_edge": RECEIVER,
        "to_sumo_edge": AFTER,
        "action": "CAN_RECEIVE" if free else "WAIT",
        "reason": "TURN_BATCH_FITS" if free else "INSUFFICIENT_RECEIVING_LANE",
    }
    return assess_edge(
        NEXT, LAST, graph(), prediction, turn, {"action": "NOMINAL"}, event, sample, t
    )


def monitor(key, trace, signals, links, case, info, crossing):
    # Same shadow monitor on all policies. Score the first READY of each continuous episode.
    history = ObservationHistory()
    last = None
    claims = []
    near = False
    for t, frame in trace.items():
        if t >= crossing or key not in frame:
            continue
        ev = frame[key]
        lane = ev["lane"].rsplit("_", 1)[1]
        close = info["lengths"][RECEIVER] - float(ev["pos"]) <= 50
        if (close and not near) or lane != last:
            history = ObservationHistory()
        near, last = close, lane
        if readiness(t, frame, signals[t], links, case, info, lane):
            history = ObservationHistory()
            continue
        first = history.count == 1
        status, _ = history.record((t, t), t + 1, t)
        if status == "READY" and first:
            # Test against the next three seconds of real signal and entrance observations.
            until = min(t + 3, crossing)
            clear = all(
                signals[s][links[lane]] == "G"
                and ready_inputs(trace[s], lane, info)[2]
                and ready_inputs(trace[s], lane, info)[0] == 0
                for s in (t + STEP * i for i in range(1, int((until - t) / STEP) + 1))
            )
            claims.append({"t": t, "lane": lane, "false": not clear, "lead_s": crossing - t})
    return claims


def measure(work, trace, states, baseline, case, info, links, dispatch):
    trips = {v.get("id"): v.attrib for v in ET.parse(work / "trips.xml").iter("tripinfo")}
    stops = {v.get("id"): v.attrib for v in ET.parse(work / "stops.xml").iter("stopinfo")}
    paths = {
        v.get("id"): [r.get("edges") for r in v.iter("route")]
        for v in ET.parse(work / "paths.xml").iter("vehicle")
    }
    if len(trips) != info["vehicles"] or any(float(t["arrival"]) < 0 for t in trips.values()):
        raise ValueError(f"Incomplete at horizon, {len(trips)}/{info['vehicles']} inserted")
    evs = {}
    for key in info["evs"]:
        trip, stop = trips[key], stops[key]
        change = case == "route_change"
        original = f"{RECEIVER} {AFTER} edge_c_to_d edge_d_to_east"
        expected = (
            [original, original.replace("edge_d_to_east", "edge_d_to_nd")] if change else [original]
        )
        if paths[key] != expected:
            raise ValueError("Emergency route mismatch")
        crossing = next(
            t
            for t, row in trace.items()
            if key in row and not row[key]["lane"].startswith(RECEIVER + "_")
        )
        claims = monitor(key, trace, states["node_b"], links, case, info, crossing)
        evs[key] = {
            "dispatch": dispatch,
            "depart": float(trip["depart"]),
            "passed_b": crossing,
            "scene": float(stop["started"]),
            "pickup": float(stop["ended"]),
            "hospital": float(trip["arrival"]),
            "waiting": float(trip["waitingTime"]),
            "path": paths[key],
            "claims": claims,
        }
    last = max(v["passed_b"] for v in evs.values())
    queue_max = clear_ticks = 0
    spill = 0.0
    recovery = None
    for t, frame in trace.items():
        side = [v for v in frame.values() if v["lane"] in SIDE_LANES and float(v["speed"]) < 0.1]
        queue_max = max(queue_max, len(side))
        if any(
            float(v["pos"]) - (1.9 if v["type"] == "motorcycle" else 4.6)
            <= fixture().pitch_cm["car"] / 100
            for v in side
        ):
            spill += STEP
        normal = all(states[n][t] == baseline[n][t] for n in ("node_a", "node_b"))
        clear_ticks = clear_ticks + 1 if t >= last and not side and normal else 0
        if clear_ticks == int(5 / STEP) and recovery is None:
            recovery = t + STEP - last - 5

    civilian = sorted(
        float(v["timeLoss"]) + float(v["departDelay"]) for k, v in trips.items() if k not in evs
    )
    claims = [claim for v in evs.values() for claim in v["claims"]]
    leads = [v["claims"][0]["lead_s"] for v in evs.values() if v["claims"]]
    collisions = [v.attrib for v in ET.parse(work / "collisions.xml").iter("collision")]
    metrics = {
        "dispatch_to_scene_s": mean(v["scene"] - v["dispatch"] for v in evs.values()),
        "ev_stopped_s": mean(v["waiting"] for v in evs.values()),
        "scene_to_hospital_s": mean(v["hospital"] - v["pickup"] for v in evs.values()),
        "civilian_avg_delay_s": mean(civilian),
        "civilian_p95_delay_s": civilian[ceil(0.95 * len(civilian)) - 1],
        "max_side_queue": queue_max,
        "spillback_s": spill,
        "throughput_180s": sum(float(v["arrival"]) < 180 for v in trips.values()),
        "recovery_s": recovery,
        "false_ready_rate": mean(c["false"] for c in claims) if claims else None,
        "readiness_lead_s": mean(leads) if leads else None,
        "safety_violations": len(collisions),
    }
    return metrics, {
        "evs": evs,
        "civilian_delays_s": civilian,
        "collisions": collisions,
        "finished": len(trips),
        "ready_claims": len(claims),
    }
