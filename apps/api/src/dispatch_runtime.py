"""Single-writer dispatch runtime. No signal authority is restored from disk."""

import asyncio
import os
import secrets
import time
from contextlib import asynccontextmanager, contextmanager
from copy import deepcopy

from fastapi import HTTPException

from apps.api.src.camera_providers import SourceError
from apps.api.src.dispatch_access import require_simulation, simulation_control_allowed
from controller.mission.dispatch_mission import (
    DispatchMissionManagerV2,
    DispatchMissionV2,
    MissionAuditEvent,
)
from controller.mission.journal import Checkpoint, MissionJournal
from controller.routing.gis_router import HCMCRoadGraph, RouteReservationManager
from controller.scheduler.dispatch_planner import DispatchPlanner, MissionPlan, PlanEvent
from controller.scheduler.inflow_gating import HOLD_S, InflowGate
from controller.vms.feeder import blocked_edges
from controller.vms.network_advisory import AdvisoryPublisher
from controller.vms.vms_manager import vms_manager

hcmc_graph = HCMCRoadGraph()
reservation_manager = RouteReservationManager(hcmc_graph)
dispatch_manager_v2 = DispatchMissionManagerV2()
planner = DispatchPlanner(hcmc_graph)
journal: MissionJournal | None = None
faults: dict[str, str] = {}
subscribers: dict[str, int] = {}


def withdraw(mid: str, reason: str, now: float):
    """Drop temporary authority under the planner lock, retaining route progress."""
    faults[mid] = reason
    state = planner.plans.get(mid)
    if state:
        state.valid_until = 0
        state.readiness.clear()
    planner._release(mid)
    planner.handover_nodes = {
        node: grant for node, grant in planner.handover_nodes.items() if grant[0] != mid
    }
    gate = planner.inflow_gate
    if gate.owner and gate.owner[0] == mid:
        gate.evaluate(
            mid, gate.owner[1], now, None, {}, None, None, active=False, source=None, stopped=reason
        )
    network = vms_manager.network
    for key in list(network.active):
        if key[0] == mid:
            del network.active[key]
            network.revision += 1


def watchdog_tick(now: float):
    """Expire leases even if nobody polls a mission or its WebSocket."""
    with planner.lock:
        gate = planner.inflow_gate
        if gate.owner and now >= gate.last_start + HOLD_S:
            withdraw(gate.owner[0], "MAX_HOLD_REACHED", now)
        planner.claims = {k: v for k, v in planner.claims.items() if v["expires_at"] > now}
        planner.handover_nodes = {k: v for k, v in planner.handover_nodes.items() if v[1] > now}
        for mid, state in planner.plans.items():
            if not state.event or not state.valid_until:
                continue
            m = dispatch_manager_v2.get_mission(mid)
            gps = m.current_gps
            if now >= state.valid_until:
                withdraw(mid, "EVENT_EXPIRED", now)
            elif not gps or not 0 <= now - gps.timestamp < 15:
                withdraw(mid, "GPS_LOST", now)
            elif not simulation_control_allowed():
                withdraw(mid, "OBSERVATION_ONLY", now)


def _save(m: DispatchMissionV2):
    if journal is not None:
        gate = planner.inflow_gate
        journal.commit(
            Checkpoint(
                graph=hcmc_graph.graph_version,
                mission=m,
                reservation=reservation_manager.get_reservation(m.mission_id),
                gate_started=gate.last_start if gate.last_start >= 0 else None,
            )
        )


@contextmanager
def mission_write(mid: str | None = None):
    """One logical operation may update GPS, route and multiple stages together."""
    with planner.lock:
        manager = dispatch_manager_v2
        before = deepcopy(manager._missions.get(mid)) if mid else None
        route = deepcopy(reservation_manager.get_reservation(mid)) if mid else None
        known = set(manager._missions) if not mid else None
        try:
            yield
            if known is not None:
                mid = next(iter(manager._missions.keys() - known), None)
            if mid in manager._missions:
                try:
                    _save(manager.get_mission(mid))
                except Exception as exc:
                    withdraw(mid, "WRITE_ABORTED", time.time())
                    raise HTTPException(503, "Mission journal unavailable") from exc
        except Exception:
            if known is not None:
                mid = next(iter(manager._missions.keys() - known), None)
            if mid and (
                manager._missions.get(mid) != before
                or reservation_manager.get_reservation(mid) != route
            ):
                withdraw(mid, "WRITE_ABORTED", time.time())
                planner.plans.pop(mid, None)
                reservation_manager.release_reservation(mid)
                if route:
                    reservation_manager._swap(route)
                if before:
                    manager._missions[mid] = before
                else:
                    removed = manager._missions.pop(mid, None)
                    if removed and removed.idempotency_key:
                        manager._idempotency_index.pop(removed.idempotency_key, None)
            raise


def _restore(db: MissionJournal):
    from apps.api.src import dispatch_access
    from apps.api.src.routers.hardware import hardware_bridge

    entries = list(db.latest(hcmc_graph.graph_version))
    if hardware_bridge.config.simulation_mode and db.stopped():
        hardware_bridge.send_frame({"cmd": "EMERGENCY_STOP"})
    dispatch_access.access.boot = secrets.token_hex(16)
    dispatch_manager_v2._missions.clear()
    dispatch_manager_v2._idempotency_index.clear()
    reservation_manager._reservations.clear()
    planner.plans.clear()
    planner.claims.clear()
    planner.handover_nodes.clear()
    planner.inflow_gate = InflowGate(planner.gateway)
    vms_manager.network = AdvisoryPublisher()
    subscribers.clear()
    faults.clear()
    now = time.time()
    for entry in entries:
        m, route = entry.mission, entry.reservation
        mid = m.mission_id
        if now < m.updated_at:
            raise ValueError("Dispatch clock moved backwards")
        if entry.gate_started is not None:
            planner.inflow_gate.last_start = max(planner.inflow_gate.last_start, entry.gate_started)
        if m.idempotency_key:
            if m.idempotency_key in dispatch_manager_v2._idempotency_index:
                raise ValueError("Duplicate dispatch idempotency key")
            dispatch_manager_v2._idempotency_index[m.idempotency_key] = mid
        dispatch_manager_v2._missions[mid] = m
        expired_route = route and route.created_at + route.ttl_sec <= now
        planner.plans[mid] = MissionPlan(
            route_id=m.checkpoint_route if m.inactive_leg_reason(now) or expired_route else None,
            version=route.route_version if route else m.route_version,
            passed=m.passed_edges.copy(),
        )
        m.current_gps = None
        if m.status in {"CLOSED", "CANCELLED"} or m.expires_at <= now:
            continue
        m.updated_at = m.reconciled_at = now
        m.audit_trail.append(
            MissionAuditEvent(
                now,
                "watchdog",
                "SERVER_RESTART",
                m.status.value,
                m.status.value,
                m.current_leg.value,
                "SERVER_RESTART",
            )
        )
        faults[mid] = "SERVER_RESTART"
        if route and not m.inactive_leg_reason(now):
            # Keep the original deadline and directed path, never an old approval.
            route.review = None
            route.consecutive_off_route_ticks = 0
            route.passed_edges.update(m.passed_edges)
            reservation_manager._swap(route)
        _save(m)


@asynccontextmanager
async def dispatch_lifespan(app):
    global journal
    if journal is not None:  # Nested clients share one API instance.
        yield
        return
    path = os.getenv("CLEARWAY_DISPATCH_JOURNAL", ".clearway/dispatch.sqlite3")
    with MissionJournal.open(path) as db:
        journal = db
        try:
            with planner.lock:
                _restore(db)

            async def monitor():
                while True:
                    await asyncio.sleep(0.25)
                    await asyncio.to_thread(watchdog_tick, time.time())
                    app.state.monitor_at = time.monotonic()

            app.state.monitor_at = time.monotonic()
            task = asyncio.create_task(monitor())
            try:
                yield
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                app.state.monitor_at = None
        finally:
            journal = None


def camera_state(meta: dict | None, now: float) -> str:
    """Provenance is assigned from the server catalog, never a request field."""
    if not meta:
        return "UNKNOWN"
    if meta.get("source_type") == "REPLAY":
        return "REPLAY"
    sample = meta.get("traffic_observation") or {}
    captured = sample.get("captured_at")
    if (
        meta.get("mode") == "AUTHORIZED_READ_ONLY"
        and meta.get("source_type") in {"SNAPSHOT", "VIDEO"}
        and sample.get("quality") == "USABLE"
        and captured
        and 0 <= now - captured.timestamp() < 10
        and (meta.get("congestion") or {}).get("freshness") == "FRESH"
    ):
        return "OBSERVED"
    return "UNKNOWN"


def camera_read(camera_id: str):
    from apps.api.src.routers.cameras import camera_catalog

    stream = camera_catalog().streams.get(camera_id)
    if stream is None:
        return None
    try:
        return stream.observe(False)[0]
    except SourceError:
        return None


def refresh_plan(mission: DispatchMissionV2, event: PlanEvent | None = None) -> dict:
    # A GET or WebSocket snapshot also publishes simulated advisories.
    require_simulation()
    with planner.lock:
        now = time.time()
        started = time.monotonic()
        if mission.inactive_leg_reason(now):
            reservation_manager.release_reservation(mission.mission_id)
        reservation = reservation_manager.get_reservation(mission.mission_id)
        mid = mission.mission_id
        previous = mission.last_event_seq
        cameras = {}

        def observe(camera_id):
            meta = camera_read(camera_id)
            cameras[camera_id] = camera_state(meta, now)
            return meta if cameras[camera_id] == "OBSERVED" else None

        def compute(sample):
            return planner.refresh(
                mission,
                reservation,
                now,
                sample,
                observe,
                control_enabled=simulation_control_allowed(),
            )

        try:
            plan = compute(event)
            # Synchronous prediction can return successfully but too late for the lease.
            state = planner.plans[mid]
            if time.monotonic() - started >= 5 or now < state.valid_until <= time.time():
                raise TimeoutError("Late planner result")
        except (TimeoutError, OSError) as exc:
            failure = "MODEL_TIMEOUT" if isinstance(exc, TimeoutError) else "SOLVER_UNAVAILABLE"
            withdraw(mid, failure, now)
            raise HTTPException(503, failure) from exc
        gps = mission.current_gps
        fresh = (
            gps
            and gps.source in {"SIMULATED_GPS", "SIMULATED_DISPATCH"}
            and 0 <= now - gps.timestamp < 15
        )
        if state.event and state.valid_until > now:
            reason = None
            if not fresh:
                reason = "GPS_LOST"
            elif plan["inflow_gate"]["reason"] == "STREAM_LOST":
                reason = "CAMERA_STALE"
            elif any(
                r["reason"] == "CONFLICTING_GATE_OBSERVATION" for r in plan["readiness"]["segments"]
            ):
                reason = "SENSOR_INCONSISTENCY"
            if reason:
                release = plan["inflow_gate"]
                withdraw(mid, reason, now)
                plan = compute(None)
                if release["action"] == "RELEASE":
                    plan["inflow_gate"] = release
            elif event and event.event_seq > previous:
                faults.pop(mid, None)
        elif (
            gps is not None
            and fresh
            and gps.timestamp >= mission.reconciled_at
            and faults.get(mid) == "SERVER_RESTART"
        ):
            faults.pop(mid, None)
        if mission.inactive_leg_reason(now) in {"CLOSED", "CANCELLED"}:
            faults.pop(mid, None)
        fault = faults.get(mid)
        plan["watchdog"] = {
            "fault": fault,
            "cameras": cameras,
            "gps": "SIMULATED" if fresh else "UNKNOWN",
            "evidence": "SIMULATED"
            if not fault and state.event and now < state.valid_until
            else "UNKNOWN",
            "fallback": "KEEP_REVIEWED_PROGRAM" if fault else None,
        }
        accepted = planner.plans[mission.mission_id].event
        blocked = blocked_edges(hcmc_graph, reservation, plan["route_id"], now)
        vms_manager.network.publish(
            plan,
            hcmc_graph,
            {
                k: v
                for k, v in accepted.advisory_alternatives.items()
                if k not in accepted.feeder_studies and v.edge_id not in blocked
            }
            if accepted
            else {},
            mission.expires_at,
            vms_manager.gantries,
        )
        return plan
