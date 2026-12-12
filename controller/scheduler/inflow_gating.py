"""One bounded, movement-specific gate in the isolated SUMO corridor fixture."""

from __future__ import annotations

from collections import deque
from typing import Annotated, Literal

from pydantic import Field, StrictBool

from ai.clearance.dispatch_prediction import Record
from controller.safety.signal_safety_gateway import SignalColor, SignalSafetyGateway

PROGRAM = "SUMO_A_PROTECTED_APPROACHES_V1"
FEEDER = "edge_sa_to_a"
RECEIVER = "edge_a_to_b"
TURN_LANE = "edge_a_to_b_0"
ESCAPE = "edge_a_to_na"
HOLD_S = 6.0
SIDE_GREEN_S = 20.0
MAX_WAIT_S = 60.0
A_STAGES = (
    ("edge_west_to_a", 36.0),
    (FEEDER, SIDE_GREEN_S),
    ("edge_b_to_a", 14.0),
    ("edge_na_to_a", 14.0),
)
YELLOW_S, ALL_RED_S = 4.0, 3.0
CYCLE_S = sum(green + YELLOW_S + ALL_RED_S for _, green in A_STAGES)
Seconds = Annotated[float, Field(ge=0)]


class GateObservation(Record):
    program_id: str
    observed_at: float
    service_start_at: float
    phase: Literal["WEST_ALL_RED", "SOUTH_DEFER_PREFIX", "OTHER"]
    all_red_elapsed_s: Seconds
    oldest_wait_s: Seconds
    arrivals_upper: Annotated[int, Field(ge=0, strict=True)]
    service_vps_lower: Annotated[float, Field(gt=0)]
    pedestrian_clear: StrictBool | None = None
    other_priority_clear: StrictBool | None = None
    alternate_access_open: StrictBool | None = None
    egress_open: StrictBool | None = None


def gate_guard(obs, now, row, onward, side, gateway: SignalSafetyGateway):
    """Run at the protected service boundary and again on fresh planner updates."""
    if obs.program_id != PROGRAM:
        return "NO_APPROVED_PHASE_PLAN"
    until = obs.service_start_at + HOLD_S
    if not 0 <= now - obs.observed_at < 10 or obs.observed_at + 10 < until:
        return "GATE_TELEMETRY_STALE"
    if obs.pedestrian_clear is not True:
        return "PEDESTRIAN_CLEARANCE"
    if obs.other_priority_clear is not True:
        return "EMERGENCY_PRIORITY_CONFLICT"
    if obs.alternate_access_open is not True or obs.egress_open is not True:
        return "ACCESS_OR_EGRESS_UNVERIFIED"
    if not side or not 0 <= now - side.observed_at < 10 or side.observed_at + 10 < until:
        return "SIDE_QUEUE_UNKNOWN"
    offered = side.queued_vehicles + obs.arrivals_upper
    if not offered:
        return "NO_FEEDER_DEMAND"
    if offered >= 0.5 * side.storage_vehicles:
        return "SIDE_SPILLBACK_RISK"
    service_s = offered / obs.service_vps_lower
    wait_at_release = obs.oldest_wait_s + max(0, until - obs.observed_at)
    if service_s > SIDE_GREEN_S - HOLD_S or wait_at_release + service_s > MAX_WAIT_S:
        return "SIDE_WAIT_LIMIT"
    storage = row.get("downstream") or {}
    if (storage.get("from_sumo_edge"), storage.get("to_sumo_edge")) != ("edge_west_to_a", RECEIVER):
        return "MOVEMENT_UNVERIFIED"
    receiving_lane = storage.get("lanes", {}).get(TURN_LANE, {})
    if (
        storage.get("action") != "CAN_RECEIVE"
        or not onward
        or onward.get("action") != "CAN_RECEIVE"
        or onward.get("from_sumo_edge") != RECEIVER
        or onward.get("to_sumo_edge") != "edge_b_to_c"
        or not onward.get("lanes", {}).get("edge_b_to_c_0", {}).get("turn_demand_m")
        or min(storage["valid_until"], onward["valid_until"]) < until
        or not receiving_lane.get("estimated_departures_vehicles")
    ):
        return "NO_VERIFIED_DRAIN"
    if not receiving_lane.get("queue_forecast_vehicles"):
        return "NO_BACKLOG"
    lease = row.get("reservation")
    if row.get("state") not in {"PREPARE", "ACTIVE"} or not lease or lease["expires_at"] < until:
        return "LOCAL_WINDOW_UNAVAILABLE"
    if obs.all_red_elapsed_s < gateway.node_configs.get("node_a", gateway.config).min_all_red_sec:
        return "ALL_RED_INCOMPLETE"
    colors = dict.fromkeys(("eb", "wb", "nb", "sb"), SignalColor.RED)
    colors["nb"] = SignalColor.GREEN
    review = gateway.review_advisory_window(
        colors, YELLOW_S + obs.all_red_elapsed_s, SIDE_GREEN_S - HOLD_S, "node_a"
    )
    return None if review == "ADVISORY_WINDOW_ACCEPTED" else review


class InflowGate:
    """One signal owner and one fixed prefix per service opportunity across missions."""

    def __init__(self, gateway: SignalSafetyGateway):
        self.gateway = gateway
        self.last_start = float("-inf")
        self.owner: tuple[str, str] | None = None
        self.last_action: dict | None = None
        self.history: dict[str, deque[dict]] = {}

    def _record(self, mission_id, result):
        records = self.history.setdefault(mission_id, deque(maxlen=32))
        if not records or any(
            records[-1].get(k) != result.get(k)
            for k in ("route_id", "action", "reason", "starts_at", "ends_at")
        ):
            records.append(result.copy())
        return result

    def evaluate(
        self, mission_id, route_id, now, obs, row, onward, side, *, active, source, stopped=None
    ):
        key = (mission_id, route_id)

        def decision(action, reason, duration=0):
            return {
                "action": action,
                "reason": reason,
                "mode": "SUMO_ONLY",
                "as_of": now,
                "program_id": PROGRAM,
                "signal_id": "node_a",
                "from_edge": FEEDER,
                "to_edge": RECEIVER,
                "preserved_movement": [FEEDER, ESCAPE],
                "duration_s": duration,
                "starts_at": None,
                "ends_at": None,
                "real_actuator_permitted": False,
                "route_id": route_id,
            }

        if self.owner and now >= self.last_start + HOLD_S:
            released = decision("RELEASE", "MAX_HOLD_REACHED", HOLD_S) | {
                "route_id": self.owner[1],
                "starts_at": self.last_start,
                "ends_at": self.last_start + HOLD_S,
            }
            self._record(self.owner[0], released)
            expired_key = self.owner
            self.owner = None
            if key == expired_key and (not obs or obs.service_start_at == self.last_start):
                return released
        if (
            self.owner
            and self.owner[0] != mission_id
            and active
            and source == "SUMO"
            and row.get("reason") == "SIGNAL_ALREADY_RESERVED"
        ):
            self._record(
                self.owner[0],
                decision("RELEASE", "COMPETING_DISPATCH", now - self.last_start)
                | {"route_id": self.owner[1], "starts_at": self.last_start, "ends_at": now},
            )
            self.owner = None
        owns_signal = self.owner is not None and self.owner[0] == mission_id
        reason = None
        if owns_signal and self.owner != key:
            reason = "ROUTE_REPLACED"
        elif not active or not obs or source != "SUMO":
            reason = stopped or "NO_ACTIVE_GATE_REQUEST"
        elif self.owner and self.owner != key:
            reason = "COMPETING_MISSION"
        else:
            reason = gate_guard(obs, now, row, onward, side, self.gateway)
        if not reason and self.owner == key:
            if (
                self.last_action
                and obs.service_start_at == self.last_start
                and obs.phase
                in {
                    "WEST_ALL_RED",
                    "SOUTH_DEFER_PREFIX",
                }
            ):
                return self.last_action.copy()
            reason = "PHASE_WINDOW_CHANGED"
        if not reason:
            if (
                obs.phase != "WEST_ALL_RED"
                or not 0 <= now - obs.service_start_at < 0.5
                or not 0 <= obs.service_start_at - obs.observed_at <= 0.5
            ):
                reason = "OUTSIDE_SERVICE_BOUNDARY"
            elif obs.service_start_at < self.last_start + CYCLE_S:
                reason = "PROTECTED_SERVICE_DUE"
        if reason:
            if owns_signal and self.owner:
                released_route = self.owner[1]
                self.owner = None
                return self._record(
                    mission_id,
                    decision("RELEASE", reason)
                    | {
                        "route_id": released_route,
                        "starts_at": self.last_start,
                        "ends_at": now,
                        "duration_s": max(0, now - self.last_start),
                    },
                )
            result = decision("BLOCKED" if obs and active else "NOMINAL", reason)
            return self._record(mission_id, result) if obs else result
        self.last_start = obs.service_start_at
        self.owner = key
        self.last_action = decision("DEFER_TURN", "DRAIN_WITH_RECEIVING_SPACE", HOLD_S) | {
            "starts_at": self.last_start,
            "ends_at": self.last_start + HOLD_S,
            "side_queued_vehicles": side.queued_vehicles,
            "side_storage_vehicles": side.storage_vehicles,
            "oldest_wait_s": obs.oldest_wait_s,
        }
        return self._record(mission_id, self.last_action.copy())
