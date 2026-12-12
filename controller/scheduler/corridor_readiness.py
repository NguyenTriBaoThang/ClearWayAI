"""Read-only, expiring handover assessments for a directed simulated mission leg."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from xml.etree.ElementTree import ParseError

from pydantic import Field, StrictBool, model_validator

from ai.clearance.dispatch_prediction import Ratio, Record, Seconds
from controller.scheduler.inflow_gating import ESCAPE, FEEDER, PROGRAM
from controller.scheduler.link_storage import fixture


class Region(Record):
    start: Ratio
    end: Ratio
    visibility: Literal["CLEAR", "OCCLUDED", "UNAVAILABLE"]
    confidence: Ratio
    obstruction_clear: StrictBool | None = None
    queue_m: Seconds | None = None
    occupancy: Ratio | None = None

    @model_validator(mode="after")
    def directed_extent(self):
        if self.start >= self.end:
            raise ValueError("ROI end must follow start along the directed edge")
        return self


class ProtectedPhase(Record):
    signal_id: str
    program_id: str
    from_edge: str
    to_edge: str
    protected_green: StrictBool
    conflicts_red: StrictBool
    pedestrian_clear: StrictBool
    valid_until: float


class SegmentObservation(Record):
    observed_at: float
    regions: list[Region] = Field(default_factory=list, max_length=32)
    phase: ProtectedPhase | None = None
    # Both refer to the simulated stopping place before crossing the final junction.
    terminal_stop_before_junction: StrictBool | None = None
    terminal_free_m: Seconds | None = None


@dataclass
class ObservationHistory:
    stamps: tuple[float, ...] = ()
    count: int = 0
    until: float = 0
    arrival_at: float | None = None
    near_junction: bool = False
    invalid_at: float = float("-inf")

    def record(self, stamps, until, now):
        if now >= self.until:
            self.count = 0
        if self.arrival_at is not None and min(stamps) < self.arrival_at:
            self.count = 0
            return "PREPARING", "AWAITING_ARRIVAL_RECHECK"
        if min(stamps) <= self.invalid_at:
            self.count = 0
            return "PREPARING", "AWAITING_NEW_EVIDENCE"
        if self.stamps and any(a < b for a, b in zip(stamps, self.stamps, strict=True)):
            self.count = 0
            return "UNKNOWN", "OUT_OF_ORDER_EVIDENCE"
        if not self.stamps or all(a > b for a, b in zip(stamps, self.stamps, strict=True)):
            self.count = min(2, self.count + 1)
            self.stamps = stamps
            self.until = until
        elif self.count:
            self.until = min(self.until, until)
        if self.count >= 2:
            return "READY", "TWO_VERIFIED_OBSERVATIONS"
        return "PREPARING", "AWAITING_REPEAT_OBSERVATION"


def region_status(regions):
    if not regions:
        return "UNKNOWN", "NO_ROI_OBSERVATION"
    if any(
        r.visibility == "CLEAR" and r.confidence >= 0.8 and r.obstruction_clear is False
        for r in regions
    ):
        return "BLOCKED", "OBSTRUCTION_OBSERVED"
    extent = 0.0
    for r in sorted(regions, key=lambda item: item.start):
        if r.visibility != "CLEAR" or r.confidence < 0.8 or r.obstruction_clear is not True:
            return "PARTIAL", "VISIBILITY_UNVERIFIED"
        if r.queue_m is None or r.occupancy is None:
            return "PARTIAL", "ROI_TRAFFIC_UNKNOWN"
        if r.queue_m > 0 or r.occupancy > 0.2:
            return "NOT_READY", "ROI_TRAFFIC_LOAD"
        if r.start > extent:
            return "PARTIAL", "COVERAGE_GAP"
        extent = max(extent, r.end)
    return None if extent == 1 else ("PARTIAL", "COVERAGE_GAP")


def assess_edge(eid, successor, graph, prediction, turn, gate, event, sample, now):
    if graph.edges[eid].closed or (turn and turn["reason"] == "EXIT_BLOCKED"):
        return "BLOCKED", "ROAD_OR_EXIT_BLOCKED"
    if prediction["status"] != "UPCOMING":
        return "UNKNOWN", prediction["status"]
    if not event:
        return "UNKNOWN", "NO_CURRENT_EVENT"
    edge_input = event.edges.get(eid)
    if edge_input and edge_input.camera_id:
        if prediction.get("camera_roi"):
            return "PARTIAL", "CAMERA_SNAPSHOT_ONLY"
        return "UNKNOWN", "CAMERA_LOST_OR_STALE"
    if event.source != "SUMO" or not sample or not 0 <= now - sample.observed_at < 10:
        return "UNKNOWN", "NO_FRESH_SIMULATION_OBSERVATION"
    if not prediction["sumo_edge_id"]:
        return "PARTIAL", "UNMAPPED_SIMULATION_EDGE"
    coverage = region_status(sample.regions)
    if coverage:
        return coverage
    if successor is None:
        if sample.terminal_stop_before_junction is not True or sample.terminal_free_m is None:
            return "PARTIAL", "TERMINAL_STOP_UNVERIFIED"
        try:
            pitch_cm = fixture().pitch_cm["emergency_ambulance"]
        except (OSError, KeyError, TypeError, ValueError, OverflowError, ParseError):
            return "PARTIAL", "STORAGE_PROFILE_UNAVAILABLE"
        if sample.terminal_free_m * 100 < pitch_cm:
            return "NOT_READY", "TERMINAL_SPACE_INSUFFICIENT"
        return None
    if graph.edges[eid].to_node != graph.edges[successor].from_node:
        return "PARTIAL", "DISCONTINUOUS_ROUTE"
    if turn["action"] != "CAN_RECEIVE":
        constrained = turn["reason"] in {
            "NO_RECEIVING_SPACE",
            "LINK_OVERSATURATED",
            "INSUFFICIENT_RECEIVING_LANE",
        }
        return ("NOT_READY" if constrained else "PARTIAL"), turn["reason"]
    batch = event.downstream[eid].turn_batch or {}
    if not any(mix.get("emergency_ambulance", 0) for mix in batch.values()):
        return "PARTIAL", "EV_RECEIVING_SPACE_UNVERIFIED"
    movement = (turn["from_sumo_edge"], turn["to_sumo_edge"])
    if gate["action"] == "DEFER_TURN" and movement == (gate["from_edge"], gate["to_edge"]):
        return "NOT_READY", "TURN_DEFERRED"
    phase = sample.phase
    signal = prediction["sumo_signal_id"]
    gate_obs = event.inflow_gate
    if (
        signal == "node_a"
        and gate_obs
        and gate_obs.program_id == PROGRAM
        and sample.observed_at <= gate_obs.observed_at <= now
        and now - gate_obs.observed_at < 10
        and (
            gate_obs.phase == "WEST_ALL_RED"
            or (gate_obs.phase == "SOUTH_DEFER_PREFIX" and movement != (FEEDER, ESCAPE))
        )
    ):
        return "NOT_READY", "CONFLICTING_GATE_OBSERVATION"
    programs = {"node_a": PROGRAM, "node_b": "SUMO_B_DRAIN_V1"}
    if (
        not phase
        or phase.signal_id != signal
        or phase.program_id != programs.get(signal)
        or (phase.from_edge, phase.to_edge) != movement
        or phase.valid_until <= now
    ):
        return "PARTIAL", "PROTECTED_PHASE_UNVERIFIED"
    if not (phase.protected_green and phase.conflicts_red and phase.pedestrian_clear):
        return "NOT_READY", "PHASE_UNSAFE"
    return None


def aggregate(states):
    active = set(states) - {"RELEASED"}
    if not active:
        return "RELEASED" if states else "UNKNOWN"
    if "BLOCKED" in active:
        return "BLOCKED"
    if "PARTIAL" in active or ("UNKNOWN" in active and len(active) > 1):
        return "PARTIAL"
    for status in ("UNKNOWN", "NOT_READY", "PREPARING", "READY"):
        if status in active:
            return status


def corridor_readiness(mission, plan, graph, forecasts, rows, gate, event, stopped, now):
    segments = []
    current_edge = next(
        (
            eid
            for eid in plan.path
            if eid not in plan.passed and forecasts.get(eid, {}).get("status") == "UPCOMING"
        ),
        None,
    )
    entered_edge = current_edge if plan.current_edge and current_edge != plan.current_edge else None
    if current_edge:
        plan.current_edge = current_edge
    for index, eid in enumerate(plan.path):
        history = plan.readiness.setdefault(eid, ObservationHistory())
        prediction = forecasts.get(eid, {})
        successor = plan.path[index + 1] if index + 1 < len(plan.path) else None
        turn = rows[eid]["downstream"]
        sample = event.readiness.get(eid) if event else None
        stamp = sample.observed_at if sample else None
        until = None
        source = event.source if event and sample else None
        if stopped:
            status = {
                "BLOCKED": "BLOCKED",
                "CANCELLED": "RELEASED",
                "CLOSED": "RELEASED",
                "ON_SCENE": "RELEASED",
                "MISSION_EXPIRED": "RELEASED",
            }.get(stopped, "UNKNOWN")
            decision = (status, stopped)
        elif eid in plan.passed:
            decision = ("RELEASED", "EV_PASSED")
        else:
            distance = prediction.get("distance_to_junction_m")
            near = distance is not None and distance <= 50
            if eid == entered_edge or (near and not history.near_junction):
                history.arrival_at = mission.current_gps.timestamp
                history.count = 0
            history.near_junction = near
            decision = assess_edge(
                eid, successor, graph, prediction, turn, gate, event, sample, now
            )
            if event and eid in event.edges and event.edges[eid].camera_id:
                source = event.edges[eid].camera_id
                stamp = (prediction.get("camera_roi") or {}).get("observed_at")
        if decision:
            status, reason = decision
            if history.count or (sample and event.source == "SUMO"):
                history.invalid_at = max(history.invalid_at, stamp if stamp is not None else now)
            history.count = 0
        else:
            timestamps = (stamp,)
            until = min(
                plan.valid_until, mission.expires_at, mission.current_gps.timestamp + 15, stamp + 10
            )
            if successor:
                timestamps += (turn["observed_at"],)
                until = min(until, turn["valid_until"], sample.phase.valid_until)
            if now >= until:
                status, reason = "UNKNOWN", "EVIDENCE_EXPIRED"
                history.count = 0
            else:
                status, reason = history.record(timestamps, until, now)
                if history.count:
                    until = history.until
        segments.append(
            {
                "edge_id": eid,
                "state": status,
                "reason": reason,
                "source": source,
                "observed_at": stamp,
                "valid_until": until,
                "observations": history.count,
                "arrival_recheck_at": history.arrival_at,
            }
        )
    state = aggregate([s["state"] for s in segments])
    if not segments and stopped in {
        "CANCELLED",
        "CLOSED",
        "ON_SCENE",
        "MISSION_EXPIRED",
        "BLOCKED",
    }:
        state = "BLOCKED" if stopped == "BLOCKED" else "RELEASED"
    expiry = min((s["valid_until"] for s in segments if s["valid_until"] is not None), default=None)
    proposal = {"action": "OPERATOR_REVIEW", "valid_until": expiry} if state == "READY" else None
    return {
        "mission_id": mission.mission_id,
        "route_id": plan.route_id,
        "route_version": plan.version,
        "mode": mission.mode,
        "source": "DISPATCH_READINESS",
        "as_of": now,
        "state": state,
        "valid_until": expiry,
        "segments": segments,
        "handover": proposal,
    }
