"""Operator console for isolated V2 dispatch. All mission writes share the planner lock."""

from __future__ import annotations

import asyncio
import os
import time
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from apps.api.src import dispatch_access
from apps.api.src.dispatch_access import require_operator, require_simulation
from apps.api.src.dispatch_runtime import (
    dispatch_manager_v2 as manager,
)
from apps.api.src.dispatch_runtime import (
    hcmc_graph as graph,
)
from apps.api.src.dispatch_runtime import (
    mission_write,
    planner,
    refresh_plan,
    subscribers,
    withdraw,
)
from apps.api.src.dispatch_runtime import (
    reservation_manager as reservations,
)
from apps.api.src.routers.dispatch import GeoPointSchema, _handle_domain_error
from apps.api.src.websocket import send_bounded
from controller.mission.dispatch_mission import (
    AUTHORIZED_DISPATCH_VEHICLES,
    DispatchConflictError,
    DispatchExpiredError,
    DispatchMissionV2,
    DispatchNotFoundError,
    DispatchPermissionError,
    DispatchValidationError,
    GeoCoordinate,
    MissionAuditEvent,
    MissionLeg,
)
from controller.mission.dispatch_mission import (
    DispatchMissionStatus as Status,
)
from controller.mission.scene_zone import require_scene_access, transport_path
from controller.routing.gis_router import (
    OSM_ODBL_ATTRIBUTION,
    RouteUnavailableError,
    haversine_meters,
)
from controller.routing.traffic_route import EdgeTraffic, review_route

router = APIRouter(tags=["Dispatch command center"])
BASE = "/api/v2/dispatch/console"
OPERATOR = "demo-operator"
Mode = Literal["OBSERVE", "REPLAY", "SIMULATION"]


@router.get(BASE)
def console_config(mode: Mode, response: Response):
    if mode == "SIMULATION":
        require_simulation()
    response.headers["Cache-Control"] = "no-store"
    return {
        "mode": mode,
        "source": graph.graph_version,
        "as_of": time.time(),
        "instance_id": dispatch_access.access.boot,
        "simulation_allowed": dispatch_access.simulation_control_allowed(),
        "operator_configured": len(os.getenv("CLEARWAY_DEMO_OPERATOR_KEY", "").encode()) >= 32,
        "vehicles": sorted(AUTHORIZED_DISPATCH_VEHICLES),
        "attribution": OSM_ODBL_ATTRIBUTION,
        "nodes": [
            {"id": n.node_id, "label": n.name, "lat": n.lat, "lon": n.lon}
            for n in graph.nodes.values()
        ],
        "edges": {eid: edge.geometry for eid, edge in graph.edges.items()},
    }


class SimulationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["SIMULATION"]


class Create(SimulationRequest):
    origin: GeoPointSchema
    scene: GeoPointSchema
    hospital: GeoPointSchema | None = None
    vehicle_id: str


class Command(SimulationRequest):
    revision: int = Field(ge=1)
    route_version: int = Field(ge=1)
    route_id: str
    node_id: str | None = None
    traffic: dict[str, EdgeTraffic] | None = Field(default=None, max_length=100)
    reason: str = Field(default="", max_length=180)


def _point(p: GeoPointSchema):
    GeoCoordinate(p.lat, p.lon)
    node = graph.nearest_node(p.lat, p.lon)
    if haversine_meters(p.lat, p.lon, node.lat, node.lon) > 50:
        raise HTTPException(422, "Choose a point within 50 m of a demo junction")
    return GeoCoordinate(p.lat, p.lon, node.name)


def _route(start, end, version):
    route = graph.compute_route(start.lat, start.lon, end.lat, end.lon, route_version=version)
    if not route.edge_ids:
        raise HTTPException(422, "Choose distinct junctions for each leg")
    return route


def _snapshot(m: DispatchMissionV2):
    require_simulation()
    if m.mode != "SIMULATION":
        raise HTTPException(409, "Not a simulation mission")
    plan = refresh_plan(m)
    mission = m.to_dict()
    mission.pop("idempotency_key", None)
    lock = reservations.get_reservation(m.mission_id)
    return {
        "mission": mission,
        "revision": len(m.audit_trail),
        "plan": plan,
        "route_review": lock.review if lock else None,
        "lock_until": lock.created_at + lock.ttl_sec if lock else None,
        "as_of": plan["as_of"],
        "mode": m.mode,
        "source": plan["source"],
    }


@router.post(BASE + "/missions", dependencies=[Depends(require_operator)], status_code=201)
def dispatch(req: Create, key: str = Header(alias="Idempotency-Key", min_length=1, max_length=96)):
    try:
        with mission_write():
            origin, scene = _point(req.origin), _point(req.scene)
            hospital = _point(req.hospital) if req.hospital else None
            first = _route(origin, scene, 1)
            if hospital:
                _route(scene, hospital, 2)
            m, created = manager.create_mission(
                req.vehicle_id, origin, scene, hospital, idempotency_key=key, actor=OPERATOR
            )
            if created:
                reservations.create_soft_reservation(m.mission_id, first)
                manager.update_gps(m.mission_id, origin.lat, origin.lon)
                manager.transition_status(
                    m.mission_id, Status.PLANNED, OPERATOR, "Demo route locked"
                )
            return _snapshot(m)
    except RouteUnavailableError as exc:
        raise HTTPException(422, "No feasible route on the demo graph") from exc
    except (
        DispatchValidationError,
        DispatchConflictError,
        DispatchExpiredError,
        DispatchNotFoundError,
        DispatchPermissionError,
    ) as exc:
        raise _handle_domain_error(exc) from exc


def _reroute(m: DispatchMissionV2, target, cmd: Command, approve: bool):
    mid = m.mission_id
    lock = reservations.get_reservation(mid)
    if not lock or lock.route_id != cmd.route_id or lock.route_version != cmd.route_version:
        raise HTTPException(409, "No matching route lock")
    now = time.time()
    end = graph.nearest_node(target.lat, target.lon).node_id
    scene = graph.nearest_node(m.scene.lat, m.scene.lon).node_id
    released = []
    if approve:
        previous = lock.review
        fix = m.current_gps
        if (
            m.audit_trail[-1].event_type != "AWAITING_OPERATOR_CONFIRMATION"
            or not previous
            or not previous["pending"]
            or not fix
            or not 0 <= now - fix.timestamp < 15
            or not 0 <= now - previous["as_of"] < 15
            or cmd.node_id
            or cmd.traffic is not None
        ):
            raise HTTPException(409, "Recheck the simulated position before approval")
        start = graph.nearest_node(fix.lat, fix.lon).node_id
        review = review_route(
            graph,
            lock,
            start,
            end,
            lock.traffic,
            now,
            reservations.hysteresis_ticks,
            scene_node=scene,
        )
        if (
            start != previous["start"]
            or not review["pending"]
            or review["reason"] != previous["reason"]
            or review["proposed"] != previous["proposed"]
            or review["current"] != previous["current"]
        ):
            raise HTTPException(409, "Route conditions changed. Check the position again")
        released = lock.active_edges
        replacement = reservations.replace_reviewed(lock, review["proposed"]["edge_ids"], now)
        m.route_version = replacement.route_version
        action = "REROUTED_AND_RELEASED"
    else:
        node = graph.nodes.get(cmd.node_id or "")
        if not node or node.node_id == end:
            raise HTTPException(422, "Select a demo position before the destination")
        traffic = lock.traffic if cmd.traffic is None else cmd.traffic
        review = review_route(
            graph,
            lock,
            node.node_id,
            end,
            traffic,
            now,
            reservations.hysteresis_ticks,
            scene_node=scene,
        )
        manager.update_gps(mid, node.lat, node.lon)
        lock.review, lock.traffic = review, traffic
        m.traffic = traffic.copy()
        action = "AWAITING_OPERATOR_CONFIRMATION" if review["pending"] else "HOLD_SOFT_RESERVATION"
    m.updated_at = time.time()
    m.audit_trail.append(
        MissionAuditEvent(
            timestamp=m.updated_at,
            actor=OPERATOR,
            event_type=action,
            from_status=m.status.value,
            to_status=m.status.value,
            leg=m.current_leg.value,
            reason=f"{action} · {review['reason']} · route v{m.route_version}",
            metadata={
                "released_edges": released,
                "proposed_edges": (review["proposed"] or {}).get("edge_ids"),
            },
        )
    )


Action = Literal[
    "depart",
    "arrive",
    "pickup",
    "recover",
    "close",
    "cancel",
    "check",
    "approve",
    "unavailable",
    "destination",
    "locate",
]


def _hospital(m: DispatchMissionV2, action: Action, cmd: Command, version: int):
    moving = m.current_leg == MissionLeg.SCENE_TO_HOSPITAL and m.status in {
        Status.PLANNED,
        Status.PASSING,
    }
    if not m.hospital or (m.status != Status.ON_SCENE and not moving):
        raise HTTPException(409, "Hospital changes require a scene stop or an active transport")
    previous = graph.nearest_node(m.hospital.lat, m.hospital.lon)
    now = time.time()
    if action == "unavailable":
        if m.hospital_unavailable:
            raise HTTPException(409, "Already unavailable")
        m.unavailable_nodes.add(previous.node_id)
        m.hospital_unavailable = True
        kind = "HOSPITAL_UNAVAILABLE"
        reason = f"{previous.name} unavailable in simulation. Select a replacement."
    else:
        node = graph.nodes.get(cmd.node_id or "")
        if not node or node == previous:
            raise HTTPException(422, "Select a different demo destination")
        target = GeoCoordinate(node.lat, node.lon, node.name)
        start = m.scene
        if moving:
            gps = m.current_gps
            if not gps or gps.source != "SIMULATED_GPS" or not 0 <= now - gps.timestamp < 15:
                raise HTTPException(409, "Refresh the simulated position first")
            start = _point(GeoPointSchema(lat=gps.lat, lon=gps.lon))
        path = transport_path(m, graph, start, target, now)
        if moving:
            m.route_version = max(version, m.route_version) + 1
            reservations.reserve_transport(m.mission_id, m.route_version, path, m.traffic)
        m.hospital = target
        m.hospital_unavailable = False
        kind = "TRANSPORT_REDIRECTED" if moving else "DESTINATION_CHANGED"
        reason = f"{previous.name} → {node.name} · {kind}"
    m.updated_at = now
    m.audit_trail.append(
        MissionAuditEvent(
            timestamp=now,
            actor=OPERATOR,
            event_type=kind,
            from_status=m.status.value,
            to_status=m.status.value,
            leg=m.current_leg.value,
            reason=reason,
            metadata={"previous_node": previous.node_id, "route_version": m.route_version},
        )
    )


def _apply(m: DispatchMissionV2, action: Action, cmd: Command):
    mid = m.mission_id
    snapshot = _snapshot(m)
    plan = snapshot["plan"]
    if (cmd.revision, cmd.route_version, cmd.route_id) != (
        snapshot["revision"],
        plan["route_version"],
        plan["route_id"],
    ):
        raise HTTPException(409, "Mission or route changed. Review the latest snapshot")
    if m.is_expired:
        raise HTTPException(409, "Mission expired")
    if m.reconciled_at and not m.current_gps and action in {"depart", "arrive", "approve"}:
        raise HTTPException(409, "Check position again after server restart")
    target = m.scene if m.current_leg == MissionLeg.DISPATCH_TO_SCENE else m.hospital
    if action != "check" and cmd.traffic is not None:
        raise HTTPException(422, "Traffic snapshots are accepted only on position checks")
    if cmd.node_id is not None and action not in {"check", "destination", "locate"}:
        raise HTTPException(422, "Unexpected junction")
    review = snapshot["route_review"]
    if (
        action in {"depart", "arrive"}
        and review
        and review["reason"] in {"NO_FEASIBLE_ROUTE", "ROUTE_BLOCKED", "OFF_ROUTE"}
    ):
        raise HTTPException(409, "Resolve the route issue before continuing")
    if action == "cancel":
        if not cmd.reason.strip():
            raise HTTPException(422, "A cancellation reason is required")
        # Never persist the free-text operator input in the mission timeline.
        manager.cancel_mission(mid, OPERATOR, "Exercise cancelled by operator")
    elif action in {"unavailable", "destination"}:
        _hospital(m, action, cmd, plan["route_version"])
    elif action == "locate" and (
        m.status == Status.ON_SCENE
        or (m.hospital_unavailable and m.status in {Status.PLANNED, Status.PASSING})
    ):
        node = graph.nodes.get(cmd.node_id or "")
        if not node:
            raise HTTPException(422, "Select a simulated position")
        manager.update_gps(mid, node.lat, node.lon)
    elif action in {"check", "approve"} and target and m.status in {Status.PLANNED, Status.PASSING}:
        _reroute(m, target, cmd, action == "approve")
    elif action == "depart" and m.status == Status.PLANNED and plan["status"] == "TRACKING":
        # The exercise can proceed under partial coverage. Never manufacture READY evidence.
        if m.current_gps:
            manager.update_gps(mid, m.current_gps.lat, m.current_gps.lon)
        manager.transition_status(mid, Status.PREPARING, OPERATOR)
        manager.transition_status(
            mid, Status.PARTIAL, OPERATOR, "Demo departure without verified green"
        )
        manager.transition_status(mid, Status.PASSING, OPERATOR, "Simulated travel started")
    elif (
        action == "arrive"
        and m.status == Status.PASSING
        and target
        and plan["status"] == "TRACKING"
    ):
        if m.current_leg == MissionLeg.DISPATCH_TO_SCENE:
            require_scene_access(plan)
        manager.update_gps(mid, target.lat, target.lon)
        following = (
            Status.ON_SCENE if m.current_leg == MissionLeg.DISPATCH_TO_SCENE else Status.RECOVERY
        )
        manager.transition_status(mid, following, OPERATOR, "Simulated arrival confirmed")
    elif action == "pickup" and m.status == Status.ON_SCENE and m.hospital:
        path = transport_path(m, graph, m.scene, m.hospital, time.time())
        manager.confirm_patient_pickup(mid, OPERATOR)
        reservations.reserve_transport(mid, m.route_version, path, m.traffic)
    elif action == "recover" and m.status == Status.ON_SCENE and not m.hospital:
        manager.transition_status(mid, Status.RECOVERY, OPERATOR, "Scene-only exercise finished")
    elif action == "close" and m.status == Status.RECOVERY:
        manager.transition_status(mid, Status.CLOSED, OPERATOR)
    else:
        raise HTTPException(409, "Action unavailable for this stage or route lock")
    return _snapshot(m)


@router.post(BASE + "/missions/{mission_id}/{action}", dependencies=[Depends(require_operator)])
def command(mission_id: str, action: Action, req: Command):
    try:
        with mission_write(mission_id):
            return _apply(manager.get_mission(mission_id), action, req)
    except RouteUnavailableError as exc:
        raise HTTPException(422, "No feasible route on the demo graph") from exc
    except (
        DispatchValidationError,
        DispatchConflictError,
        DispatchExpiredError,
        DispatchNotFoundError,
        DispatchPermissionError,
    ) as exc:
        raise _handle_domain_error(exc) from exc


def _read(mid: str):
    with planner.lock:
        return _snapshot(manager.get_mission(mid))


@router.get(BASE + "/missions/{mission_id}", dependencies=[Depends(require_operator)])
def resume(mission_id: str, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        return _read(mission_id)
    except DispatchNotFoundError as exc:
        raise _handle_domain_error(exc) from exc


@router.websocket("/ws/v2/dispatch/{mission_id}")
async def mission_stream(socket: WebSocket, mission_id: str):
    """One signed subscription. Each stream starts with a complete snapshot at sequence 1."""
    await socket.accept()
    subscribed = False
    try:
        auth = await asyncio.wait_for(socket.receive_json(), timeout=5)
        if not isinstance(auth, dict) or not all(isinstance(v, str) for v in auth.values()):
            raise HTTPException(401)
        authority = dispatch_access.access
        authority.verify_fields("WS", socket.url.path, auth, b"")
        with planner.lock:
            subscribers[mission_id] = subscribers.get(mission_id, 0) + 1
            subscribed = True
        sequence = 0
        previous = None
        while authority is dispatch_access.access:
            snapshot = await run_in_threadpool(_read, mission_id)
            sequence += 1
            revision = snapshot["revision"]
            event = "snapshot" if sequence == 1 else ("mission" if previous != revision else "plan")
            await send_bounded(
                socket, {"version": 1, "sequence": sequence, "event": event, "data": snapshot}
            )
            previous = revision
            await asyncio.sleep(1)
    except WebSocketDisconnect:
        return
    except DispatchNotFoundError:
        await socket.close(4404)
    except (ValueError, HTTPException, asyncio.TimeoutError):
        await socket.close(4403)
    finally:
        if subscribed:
            with planner.lock:
                subscribers[mission_id] -= 1
                if not subscribers[mission_id]:
                    del subscribers[mission_id]
                    state = planner.plans.get(mission_id)
                    if state and state.valid_until > 0:
                        withdraw(mission_id, "WS_DISCONNECTED", time.time())
