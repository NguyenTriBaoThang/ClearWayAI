"""Event-driven, process-local scheduling for the offline V2 dispatch service."""

from __future__ import annotations

from dataclasses import dataclass, field
from threading import RLock
from typing import Annotated

from pydantic import Field

from ai.clearance.dispatch_prediction import PLAN, QUEUE, Record
from controller.mission.dispatch_forecast import ForecastRequest, active_dispatch_route, forecast
from controller.mission.dispatch_mission import (
    DispatchConflictError,
    DispatchMissionV2,
    DispatchValidationError,
)
from controller.mission.scene_zone import scene_zone
from controller.routing.corridor_graph import SUMO_NETWORK, build_corridor_for_path
from controller.routing.gis_router import (
    OSM_ODBL_ATTRIBUTION,
    HCMCRoadGraph,
    RouteUnavailableError,
    SoftRouteReservation,
)
from controller.safety.signal_safety_gateway import SignalColor, SignalSafetyGateway
from controller.scheduler.corridor_coordinator import CorridorCoordinatorConfig
from controller.scheduler.corridor_readiness import (
    ObservationHistory,
    SegmentObservation,
    corridor_readiness,
)
from controller.scheduler.inflow_gating import GateObservation, InflowGate
from controller.scheduler.link_storage import ExitWindow, route_storage
from controller.vms.feeder import FeederStudy, blocked_edges, review
from controller.vms.network_advisory import AlternativeObservation


class SideQueue(Record):
    observed_at: float
    queued_vehicles: Annotated[int, Field(ge=0, strict=True)]
    storage_vehicles: Annotated[int, Field(gt=0, strict=True)]


class PlanEvent(ForecastRequest):
    issued_at: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None
    feeder_studies: dict[str, FeederStudy] = Field(default_factory=dict, max_length=100)
    readiness: dict[str, SegmentObservation] = Field(default_factory=dict, max_length=100)
    advisory_alternatives: dict[str, AlternativeObservation] = Field(
        default_factory=dict, max_length=100
    )
    inflow_gate: GateObservation | None = None
    route_id: Annotated[str, Field(min_length=1)]
    event_seq: Annotated[int, Field(ge=1, strict=True)]
    ttl_s: Annotated[float, Field(gt=0, le=30)] = 10
    side_queues: dict[str, SideQueue] = Field(default_factory=dict, max_length=100)
    downstream: dict[str, ExitWindow] = Field(default_factory=dict, max_length=100)

    def predates(self, cutoff: float) -> bool:
        """A newly signed envelope cannot make pre-restart observations fresh again."""

        def stale(sample):
            if isinstance(sample, dict):
                return any(
                    (
                        key in {"observed_at", "timestamp", "service_start_at"}
                        and isinstance(value, (int, float))
                        and value < cutoff
                    )
                    or stale(value)
                    for key, value in sample.items()
                )
            return isinstance(sample, list) and any(stale(value) for value in sample)

        return cutoff > 0 and stale(self.model_dump())


@dataclass
class MissionPlan:
    readiness: dict[str, ObservationHistory] = field(default_factory=dict)
    current_edge: str | None = None
    route_id: str | None = None
    version: int = 0
    path: list[str] = field(default_factory=list)
    roles: dict[str, list[str]] = field(default_factory=dict)
    controllable: set[str] = field(default_factory=set)
    passed: set[str] = field(default_factory=set)
    event: PlanEvent | None = None
    valid_until: float = 0
    previous_route: dict | None = None


class DispatchPlanner:
    prepare_lead_s = 10.0

    def __init__(self, graph: HCMCRoadGraph):
        self.graph = graph
        self.config = CorridorCoordinatorConfig()
        self.gateway = SignalSafetyGateway.for_simulation_network(SUMO_NETWORK)
        self.inflow_gate = InflowGate(self.gateway)
        self.lock = RLock()
        self.plans: dict[str, MissionPlan] = {}
        self.claims: dict[str, dict] = {}  # One unexpired tentative owner per SUMO signal.
        self.handover_nodes: dict[str, tuple[str, float]] = {}

    def _exclusive_readiness(self, mid: str, readiness: dict, now: float) -> dict:
        """Claim all ready links together under the planner lock, including crossing endpoints."""
        self.handover_nodes = {
            node: grant
            for node, grant in self.handover_nodes.items()
            if grant[0] != mid and grant[1] > now
        }
        ready = [row for row in readiness["segments"] if row["state"] == "READY"]
        nodes: set[str] = set()
        for row in ready:
            edge = self.graph.edges[row["edge_id"]]
            nodes.update((edge.from_node, edge.to_node))
        if nodes.intersection(self.handover_nodes):
            for row in ready:
                row.update(state="BLOCKED", reason="MISSION_CONFLICT", valid_until=None)
            readiness.update(
                state="BLOCKED", reason="MISSION_CONFLICT", handover=None, valid_until=None
            )
        elif ready:
            expiry = min(row["valid_until"] for row in ready)
            self.handover_nodes.update(dict.fromkeys(nodes, (mid, expiry)))
        return readiness

    def _release(self, mission_id: str) -> None:
        self.claims = {k: v for k, v in self.claims.items() if v["mission_id"] != mission_id}

    def _register(self, mission, state, path, version, route_id, destination, now):
        layers = build_corridor_for_path(
            self.graph,
            path,
            destination,
            250,
            2.1,
            2.8,
            route_id=route_id,
            version=version,
            timestamp=now,
            attribution=OSM_ODBL_ATTRIBUTION,
            alternatives=[],
        )
        edges = {
            f["properties"]["edge_id"]: f["properties"]
            for f in layers["features"]
            if f["properties"]["layer"] == "edge"
        }
        previous = None
        if state.route_id is not None:
            previous = {
                "route_id": state.route_id,
                "route_version": state.version,
                "state": "RELEASE",
                "reason": "ROUTE_REPLACED",
                "released_at": now,
                "edge_ids": list(state.roles),
            }
        self._release(mission.mission_id)
        roles = {eid: edge["roles"] for eid, edge in edges.items()}
        # The T64 buffer follows the destination. Keep the original scene on leg two.
        if mission.patient_picked_up:
            zone = scene_zone(mission, self.graph, path, now)
            for role in ("approach", "egress"):
                for eid in zone[role]:
                    if role not in roles.setdefault(eid, []):
                        roles[eid].append(role)
        plan = MissionPlan(
            route_id=route_id,
            passed=mission.passed_edges.copy() if mission.checkpoint_route == route_id else set(),
            version=version,
            path=list(path),
            roles=roles,
            controllable={
                a
                for a, b in zip(path, path[1:], strict=False)
                if b in edges[a]["controllable_movements"]
            },
            previous_route=previous,
        )
        self.plans[mission.mission_id] = plan
        return plan

    @staticmethod
    def _row(eid, roles):
        priority = (
            "SCENE_ZONE"
            if "approach" in roles or "egress" in roles
            else ("FEEDER_DOWNSTREAM" if "feeder" in roles or "exit" in roles else "ROUTE")
        )
        return {
            "edge_id": eid,
            "roles": roles,
            "monitor_priority": priority,
            "state": "MONITORING",
            "reason": "CORRIDOR_OBSERVATION",
            "deadline_at": None,
            "clearance": None,
            "eta_basis": None,
            "eta_lower_s": None,
            "eta_upper_s": None,
            "distance_to_junction_m": None,
            "expected_benefit_s": None,
            "confidence": "UNKNOWN",
            "side_queue_ratio": None,
            "side_queue_observed_at": None,
            "safety_review": None,
            "service_window_s": None,
            "reservation": None,
            "downstream": None,
        }

    def _schedule(self, mission, plan, row, prediction, now):
        eid = row["edge_id"]
        if prediction["status"] == "PASSED":
            plan.passed.add(eid)
        if eid in plan.passed:
            row.update(state="RELEASE", reason="VEHICLE_PASSED")
            return
        row.update(
            deadline_at=prediction["deadline_at"],
            clearance=prediction.get("clearance"),
            eta_basis=prediction.get("eta_basis"),
            eta_lower_s=prediction["eta_lower_s"],
            eta_upper_s=prediction["eta_upper_s"],
            distance_to_junction_m=prediction["distance_to_junction_m"],
        )
        event = plan.event
        if event and now >= plan.valid_until:
            row.update(state="RELEASE", reason="EVENT_EXPIRED")
            return
        if prediction["status"] != "UPCOMING":
            row["reason"] = prediction["status"]
            return
        # A local arrival notice can inform drivers even when the phase model cannot authorize a lease.
        stamp = prediction.get("traffic_timestamp")
        if (
            event
            and event.source == "SUMO"
            and prediction.get("traffic_source") == "SUMO"
            and prediction["sumo_signal_id"]
            and stamp is not None
            and 0 <= now - stamp < 10
            and mission.current_gps
            and mission.current_gps.source == "SIMULATED_GPS"
            and prediction["distance_to_junction_m"] is not None
            and prediction["distance_to_junction_m"] <= self.config.horizon_distance_m
            and prediction["eta_upper_s"] is not None
            and prediction["eta_upper_s"] <= self.config.horizon_time_sec
        ):
            row["advisory_window"] = {
                "signal_id": prediction["sumo_signal_id"],
                "expires_at": min(plan.valid_until, stamp + 10, mission.current_gps.timestamp + 15),
            }
        if not event or prediction["deadline_at"] is None:
            row["reason"] = (prediction["clearance"] or {}).get("reason", "AWAITING_EVIDENCE")
            return
        if eid not in plan.controllable or prediction["plan_id"] != PLAN:
            row["reason"] = "MOVEMENT_UNVERIFIED"
            return
        clearance = prediction["clearance"]
        lower, upper = prediction["eta_lower_s"], prediction["eta_upper_s"]
        row["confidence"] = "QUEUE_ONLY" if clearance["model"] == QUEUE else "MODEL_CALIBRATED"
        row["expected_benefit_s"] = min(clearance["point_s"], max(0, lower - event.transition_s))
        horizon = self.config.horizon_time_sec
        if (
            prediction["eta_s"] > horizon
            or prediction["distance_to_junction_m"] > self.config.horizon_distance_m
            or prediction["trigger_in_s"] > self.prepare_lead_s
        ):
            row["reason"] = "OUTSIDE_LOCAL_WINDOW"
            return
        if upper - lower > horizon:
            row["reason"] = "ETA_WINDOW_TOO_WIDE"
            return
        side = event.side_queues.get(eid)
        row["side_queue_observed_at"] = side.observed_at if side else None
        if not side or not 0 <= now - side.observed_at < 10:
            row["reason"] = "SIDE_QUEUE_UNKNOWN"
            return
        ratio = side.queued_vehicles / side.storage_vehicles
        row["side_queue_ratio"] = ratio
        if ratio >= self.config.spillback_threshold_ratio:
            row["reason"] = "SIDE_QUEUE_PRESSURE"
            return
        if row["expected_benefit_s"] <= 0:
            row["reason"] = "INSUFFICIENT_SERVICE_TIME"
            return
        colors = dict.fromkeys(("eb", "wb", "nb", "sb"), SignalColor.RED)
        colors["eb"] = SignalColor.GREEN
        service = max(self.gateway.config.min_green_sec, clearance["upper_s"] + event.buffer_s)
        row["service_window_s"] = service
        storage = row["downstream"]
        if storage is None or storage["action"] != "CAN_RECEIVE":
            row["reason"] = storage["reason"] if storage else "NO_CONFIRMED_EXIT"
            row["expected_benefit_s"] = None
            return
        latest_start = storage["window_end"] - event.transition_s - service
        if max(now, prediction["deadline_at"]) >= latest_start:
            row["reason"] = "STORAGE_HORIZON_TOO_SHORT"
            return
        review = self.gateway.review_advisory_window(
            colors, event.transition_s, service, prediction["sumo_signal_id"]
        )
        row["safety_review"] = review
        if review != "ADVISORY_WINDOW_ACCEPTED":
            row["reason"] = review
            return
        signal = prediction["sumo_signal_id"]
        claim = self.claims.get(signal)
        if claim and claim["mission_id"] != mission.mission_id:
            row["reason"] = "SIGNAL_ALREADY_RESERVED"
            return
        expiry = min(
            plan.valid_until,
            mission.expires_at,
            mission.current_gps.timestamp + 15,
            prediction["traffic_timestamp"] + 10,
            side.observed_at + 10,
            storage["valid_until"],
            latest_start,
        )
        if expiry <= now:
            row.update(state="RELEASE", reason="EVIDENCE_EXPIRED")
            return
        lease = {
            "mission_id": mission.mission_id,
            "route_id": plan.route_id,
            "route_version": plan.version,
            "edge_id": eid,
            "signal_id": signal,
            "event_seq": event.event_seq,
            "expires_at": expiry,
            "type": "TENTATIVE",
        }
        self.claims[signal] = lease
        active = prediction["trigger_in_s"] <= 0
        row.update(
            state="ACTIVE" if active else "PREPARE",
            reason="DEADLINE_REACHED" if active else "PREPARATION_WINDOW",
            reservation=lease,
        )

    def refresh(
        self,
        mission: DispatchMissionV2,
        reservation: SoftRouteReservation | None,
        now: float,
        event: PlanEvent | None = None,
        camera_read=None,
        control_enabled: bool = True,
    ) -> dict:
        with self.lock:
            result = self._refresh(mission, reservation, now, event, camera_read, control_enabled)
            state = self.plans[mission.mission_id]
            if state.route_id:
                if mission.checkpoint_route != state.route_id:
                    mission.checkpoint_route = state.route_id
                    mission.last_event_seq = 0
                if state.event:
                    mission.last_event_seq = state.event.event_seq
                mission.passed_edges = state.passed.copy()
            return result

    def _refresh(self, mission, reservation, now, event, camera_read, control_enabled):
        mid = mission.mission_id
        state = self.plans.setdefault(mid, MissionPlan())
        self.claims = {k: v for k, v in self.claims.items() if v["expires_at"] > now}
        stopped = None
        try:
            path, version, route_id, destination = active_dispatch_route(
                mission, self.graph, reservation, now
            )
            if state.route_id != route_id or state.version != version or state.path != path:
                state = self._register(mission, state, path, version, route_id, destination, now)
        except (DispatchConflictError, RouteUnavailableError, DispatchValidationError) as exc:
            stopped = mission.inactive_leg_reason(now) or str(exc)
            self._release(mid)
            state.valid_until = min(state.valid_until, now)
            if event:
                raise DispatchConflictError(stopped) from exc
        if (
            not stopped
            and reservation
            and reservation.review
            and reservation.review["reason"] in {"ROUTE_BLOCKED", "NO_FEASIBLE_ROUTE", "OFF_ROUTE"}
        ):
            stopped = reservation.review["reason"]
            self._release(mid)
            state.valid_until = min(state.valid_until, now)
            if event:
                raise DispatchConflictError(stopped)
        accepted = state.event
        if not control_enabled:
            stopped = stopped or "OBSERVATION_ONLY"
            self._release(mid)
            state.valid_until = min(state.valid_until, now)
            if event:
                raise DispatchConflictError("Server mode is read-only")
        valid_until = state.valid_until
        if event:
            if event.issued_at is not None and not (
                mission.reconciled_at <= event.issued_at <= now < event.issued_at + event.ttl_s
            ):
                raise DispatchConflictError("Planner event outside its validity window")
            if event.predates(mission.reconciled_at):
                raise DispatchConflictError("Planner evidence predates server recovery")
            if (
                mission.checkpoint_route == state.route_id
                and not state.event
                and event.event_seq <= mission.last_event_seq
            ):
                raise DispatchConflictError("Obsolete planner event after recovery")
            next_edges = dict(zip(state.path, state.path[1:], strict=False))
            if any(sample.observed_at > now for sample in event.readiness.values()):
                raise DispatchValidationError("Readiness evidence cannot be observed in the future")
            if any(sample.observed_at > now for sample in event.downstream.values()):
                raise DispatchValidationError(
                    "Downstream evidence cannot be observed in the future"
                )
            if any(
                next_edges.get(eid) != sample.to_edge for eid, sample in event.downstream.items()
            ):
                raise DispatchConflictError(
                    "Storage evidence does not match the directed route movement"
                )
            if (event.route_id, event.route_version) != (state.route_id, state.version) or (
                (
                    set(event.edges)
                    | set(event.side_queues)
                    | set(event.advisory_alternatives)
                    | set(event.feeder_studies)
                    | set(event.readiness)
                )
                - set(state.path)
            ):
                raise DispatchConflictError("Event does not match the active route")
            if state.event and (
                event.event_seq < state.event.event_seq
                or (event.event_seq == state.event.event_seq and event != state.event)
            ):
                raise DispatchConflictError("Obsolete or conflicting planner event")
            if not state.event or event.event_seq > state.event.event_seq:
                accepted = event.model_copy(deep=True)
                issued = now if event.issued_at is None else event.issued_at
                valid_until = min(mission.expires_at, issued + event.ttl_s)
                if reservation and reservation.route_id == state.route_id:
                    valid_until = min(valid_until, reservation.created_at + reservation.ttl_sec)

        rows = {eid: self._row(eid, roles) for eid, roles in state.roles.items()}
        forecasts: dict = {}
        if stopped:
            for row in rows.values():
                row.update(state="RELEASE", reason=stopped)
        else:
            cfg = self.config.preclearance_config
            req: ForecastRequest
            if accepted is None or now >= valid_until:
                req = ForecastRequest(
                    route_version=state.version,
                    transition_s=cfg.yellow_duration_sec + cfg.all_red_duration_sec,
                    buffer_s=cfg.safety_buffer_sec,
                )
            else:
                req = accepted
            prediction = forecast(mission, self.graph, reservation, req, now, camera_read)
            state.event, state.valid_until = accepted, valid_until
            # Reconcile all local leases under the same lock, including withdrawn windows.
            self._release(mid)
            forecasts = {e["edge_id"]: e for e in prediction["edges"]}
            current = state.event if now < state.valid_until else None
            storage = route_storage(
                self.graph,
                state.path,
                current.downstream if current else {},
                now,
                current.source if current else None,
                forecasts,
            )
            for edge in prediction["edges"]:
                rows[edge["edge_id"]]["downstream"] = storage.get(edge["edge_id"])
                self._schedule(mission, state, rows[edge["edge_id"]], edge, now)
            if reservation and reservation.route_id == state.route_id:
                reservation.passed_edges.update(state.passed)
        current = state.event if not stopped and now < state.valid_until else None
        stream_lost = current and any(
            inputs.camera_id and eid not in state.passed and not forecasts[eid].get("camera_roi")
            for eid, inputs in current.edges.items()
        )
        if stream_lost:
            self._release(mid)
            for row in rows.values():
                if row["reservation"]:
                    row.update(state="MONITORING", reason="STREAM_LOST", reservation=None)
        gps = mission.current_gps
        zone = scene_zone(mission, self.graph, state.path, now)
        protected = set(zone["protected_edges"])
        gate_gps = gps and gps.source == "SIMULATED_GPS" and 0 <= now - gps.timestamp < 15
        if (
            current
            and current.source == "SUMO"
            and current.feeder_studies
            and not stream_lost
            and gate_gps
        ):
            blocked = blocked_edges(self.graph, reservation, state.route_id, now) | protected
            for eid, study in current.feeder_studies.items():
                if eid not in state.passed:
                    rows[eid]["feeder_review"] = review(
                        self.graph.edges,
                        self.graph.prohibited_turns,
                        state.path,
                        eid,
                        study,
                        now,
                        blocked=blocked,
                    )
        gate_row: dict = next(
            (
                row
                for row in rows.values()
                if (row.get("downstream") or {}).get("from_sumo_edge") == "edge_west_to_a"
            ),
            {},
        )
        turn = gate_row.get("downstream") or {}
        branch = gate_row.get("feeder_review")
        branch_block = branch["reason"] if branch and not branch["gate_safe"] else None
        if (
            current
            and current.inflow_gate
            and (gate_row.get("edge_id") in protected or turn.get("to_edge") in protected)
        ):
            branch_block = "SCENE_ACCESS_PROTECTED"
        gate = self.inflow_gate.evaluate(
            mid,
            state.route_id,
            now,
            current.inflow_gate if current else None,
            gate_row,
            rows.get(turn["to_edge"], {}).get("downstream") if turn else None,
            current.side_queues.get(gate_row["edge_id"]) if current and gate_row else None,
            active=not stopped
            and not branch_block
            and not stream_lost
            and gate_gps
            and mission.mode in {"SIMULATION", "DEMO_FIXTURE"},
            source=current.source if current else None,
            stopped=stopped
            or branch_block
            or ("STREAM_LOST" if stream_lost else "GPS_LOST" if not gate_gps else None),
        )
        priorities = {"SCENE_ZONE": 0, "FEEDER_DOWNSTREAM": 1, "ROUTE": 2}
        return {
            "mission_id": mid,
            "leg": mission.current_leg.value,
            "mode": mission.mode,
            "source": "DISPATCH_ROLLING_PLANNER",
            "as_of": now,
            "graph_version": self.graph.graph_version,
            "scene_zone": zone,
            "route_id": state.route_id,
            "route_version": state.version or mission.route_version,
            "route_edges": list(state.path),
            "link_recovery": {
                "passed_edges": [eid for eid in state.path if eid in state.passed],
                "remaining_edges": [eid for eid in state.path if eid not in state.passed],
                "reason": stopped or "GPS_CONFIRMED_PASSAGE",
            },
            "previous_route": state.previous_route,
            "readiness": self._exclusive_readiness(
                mid,
                corridor_readiness(
                    mission, state, self.graph, forecasts, rows, gate, current, stopped, now
                ),
                now,
            ),
            "inflow_gate": gate,
            "gate_history": list(self.inflow_gate.history.get(mid, ())),
            "event_seq": state.event.event_seq
            if state.event
            else (
                mission.last_event_seq or None
                if mission.checkpoint_route == state.route_id
                else None
            ),
            "evidence_source": state.event.source if state.event else None,
            "gps_observed_at": mission.current_gps.timestamp if mission.current_gps else None,
            "status": stopped or "TRACKING",
            "real_actuator_permitted": False,
            "edges": sorted(
                rows.values(), key=lambda r: (priorities[r["monitor_priority"]], r["edge_id"])
            ),
        }
