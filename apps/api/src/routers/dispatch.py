"""ClearWayAI V2 Coordinate-Based Dispatch Mission Router (T62)."""

from __future__ import annotations

import time
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, Field

from apps.api.src import dispatch_access
from apps.api.src.config import settings
from apps.api.src.dispatch_access import require_operator
from apps.api.src.dispatch_runtime import (
    camera_read,
    dispatch_manager_v2,
    hcmc_graph,
    mission_write,
    planner,
    refresh_plan,
    reservation_manager,
)
from controller.mission.dispatch_forecast import ForecastRequest, forecast
from controller.mission.dispatch_mission import (
    DispatchConflictError,
    DispatchExpiredError,
    DispatchMissionStatus,
    DispatchNotFoundError,
    DispatchPermissionError,
    DispatchValidationError,
    GeoCoordinate,
)
from controller.mission.scene_zone import require_scene_access, transport_path
from controller.routing.gis_router import RouteUnavailableError
from controller.scheduler.dispatch_planner import PlanEvent
from controller.scheduler.uncertainty import PlanWindow, advisory
from controller.vms.network_advisory import citizen_snapshot, demo_snapshot
from controller.vms.vms_manager import vms_manager

router = APIRouter(prefix="/api/v2/dispatch", tags=["Dispatch V2"])
readiness_router = APIRouter(prefix="/api/v2/corridor", tags=["Dispatch V2"])


@router.get("/security/context")
def security_context(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return {
        "instance_id": dispatch_access.access.boot,
        "mode": settings.SAFETY_MODE,
        "source": "DEMO_DISPATCH",
        "as_of": time.time(),
    }


@router.get("/security/audit", dependencies=[Depends(require_operator)])
def security_audit(response: Response) -> dict:
    context = security_context(response)
    authority = dispatch_access.access
    with authority.lock:
        return context | {"events": list(authority.audit)}


@router.get("/advisories")
def zone_advisories(zones: str, response: Response):
    requested = set(zones.split(","))
    if not requested or requested - vms_manager.gantries.keys():
        raise HTTPException(422, "Select corridor zones node_a through node_d")
    response.headers["Cache-Control"] = "no-store"
    with planner.lock:
        return vms_manager.network.snapshot(
            requested, time.time(), hcmc_graph, planner.inflow_gate.owner
        )


@router.get("/advisories/citizen")
def citizen_advisories(
    zone: Literal["node_a", "node_b", "node_c", "node_d"], response: Response, demo: bool = False
):
    """Read-only mock RSU. The example never enters the shared publisher."""
    response.headers["Cache-Control"] = "no-store"
    with planner.lock:
        now = time.time()
        if demo:
            if zone != "node_b":
                raise HTTPException(422, "The internal demo covers VMS-B")
            return demo_snapshot(hcmc_graph, now)
        packet = vms_manager.network.snapshot({zone}, now, hcmc_graph, planner.inflow_gate.owner)
        return citizen_snapshot(packet)


class GeoPointSchema(BaseModel):
    lat: float = Field(..., description="WGS84 latitude")
    lon: float = Field(..., description="WGS84 longitude")
    label: str = Field(default="", description="Human-readable location label")


class DispatchMissionCreateV2(BaseModel):
    vehicle_id: str = Field(default="AMB-339", description="Authorized vehicle ID")
    origin: GeoPointSchema
    scene: GeoPointSchema
    hospital: GeoPointSchema | None = None
    mode: str = Field(default="SIMULATION")
    source: str = Field(default="SIMULATED_DISPATCH")
    ttl_sec: float = Field(default=3600.0)
    grant_real_priority: bool = Field(
        default=False,
        description="Must remain false; clients cannot grant real public infrastructure priority.",
    )


class TransitionRequestV2(BaseModel):
    target_status: DispatchMissionStatus
    actor: str = Field(default="operator")
    reason: str = Field(default="")


class ConfirmPickupRequestV2(BaseModel):
    operator_id: str = Field(..., min_length=2)
    hospital: GeoPointSchema | None = None


class CancelRequestV2(BaseModel):
    actor: str = Field(default="operator")
    reason: str = Field(default="Cancelled by operator")


class GPSUpdateRequestV2(BaseModel):
    lat: float
    lon: float
    speed_kmh: float = Field(default=0.0, ge=0.0)
    heading_deg: float = Field(default=0.0)
    source: str = Field(default="SIMULATED_GPS")
    observed_at: float | None = Field(default=None, ge=0, allow_inf_nan=False)


def _handle_domain_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, DispatchPermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, DispatchNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, (DispatchConflictError, DispatchExpiredError)):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, DispatchValidationError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "/missions", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_operator)]
)
def create_dispatch_mission(
    req: DispatchMissionCreateV2,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    """Create a V2 two-stage dispatch mission from WGS84 origin and scene coordinates."""
    try:
        origin = GeoCoordinate(lat=req.origin.lat, lon=req.origin.lon, label=req.origin.label)
        scene = GeoCoordinate(lat=req.scene.lat, lon=req.scene.lon, label=req.scene.label)
        hospital = (
            GeoCoordinate(lat=req.hospital.lat, lon=req.hospital.lon, label=req.hospital.label)
            if req.hospital
            else None
        )
        with mission_write():
            mission, created = dispatch_manager_v2.create_mission(
                vehicle_id=req.vehicle_id,
                origin=origin,
                scene=scene,
                hospital=hospital,
                mode=req.mode,
                source=req.source,
                ttl_sec=req.ttl_sec,
                idempotency_key=idempotency_key,
                grant_real_priority=req.grant_real_priority,
            )
            return mission.to_dict() | {
                "idempotent_replay": not created,
                "plan": refresh_plan(mission),
            }
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@router.get("/missions", dependencies=[Depends(require_operator)])
def list_dispatch_missions() -> list[dict[str, Any]]:
    """List all V2 dispatch missions."""
    with planner.lock:
        return [m.to_dict() for m in dispatch_manager_v2.list_missions()]


@router.get("/missions/{mission_id}", dependencies=[Depends(require_operator)])
def get_dispatch_mission(mission_id: str) -> dict[str, Any]:
    """Retrieve a V2 dispatch mission and its full audit history."""
    try:
        with planner.lock:
            return dispatch_manager_v2.get_mission(mission_id).to_dict()
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@router.post("/missions/{mission_id}/transition", dependencies=[Depends(require_operator)])
def transition_dispatch_mission(mission_id: str, req: TransitionRequestV2) -> dict[str, Any]:
    """Transition a V2 mission through its validated state machine."""
    try:
        with mission_write(mission_id):
            current = dispatch_manager_v2.get_mission(mission_id)
            if (
                current.reconciled_at
                and not current.current_gps
                and req.target_status
                not in {
                    DispatchMissionStatus.CANCELLED,
                    DispatchMissionStatus.CLOSED,
                    DispatchMissionStatus.RECOVERY,
                    DispatchMissionStatus.BLOCKED,
                }
            ):
                raise DispatchConflictError("Check position again after server restart")
            if req.target_status == DispatchMissionStatus.ON_SCENE:
                require_scene_access(refresh_plan(dispatch_manager_v2.get_mission(mission_id)))
            mission = dispatch_manager_v2.transition_status(
                mission_id=mission_id,
                target_status=req.target_status,
                actor="demo-operator",
                reason=req.reason,
            )
            return mission.to_dict() | {"plan": refresh_plan(mission)}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@router.post(
    "/missions/{mission_id}/confirm-patient-pickup", dependencies=[Depends(require_operator)]
)
def confirm_patient_pickup(mission_id: str, req: ConfirmPickupRequestV2) -> dict[str, Any]:
    """Operator confirmation to initiate Stage 2 (SCENE_TO_HOSPITAL) from ON_SCENE."""
    try:
        hospital = (
            GeoCoordinate(lat=req.hospital.lat, lon=req.hospital.lon, label=req.hospital.label)
            if req.hospital
            else None
        )
        with mission_write(mission_id):
            current = dispatch_manager_v2.get_mission(mission_id)
            target = hospital or current.hospital
            if current.status == DispatchMissionStatus.ON_SCENE and target:
                path = transport_path(current, hcmc_graph, current.scene, target, time.time())
            else:
                path = []
            mission = dispatch_manager_v2.confirm_patient_pickup(
                mission_id=mission_id,
                operator_id="demo-operator",
                hospital=hospital,
            )
            # A T62 client without a traffic review acquires its first lock via T63.
            if path and mission.traffic:
                reservation_manager.reserve_transport(
                    mission_id, mission.route_version, path, mission.traffic
                )
            return mission.to_dict() | {"plan": refresh_plan(mission)}
    except RouteUnavailableError as exc:
        raise HTTPException(422, "No feasible route to hospital") from exc
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@router.post("/missions/{mission_id}/cancel", dependencies=[Depends(require_operator)])
def cancel_dispatch_mission(mission_id: str, req: CancelRequestV2) -> dict[str, Any]:
    """Cancel a V2 dispatch mission with audit reason."""
    try:
        with mission_write(mission_id):
            mission = dispatch_manager_v2.cancel_mission(
                mission_id=mission_id,
                actor="demo-operator",
                reason=req.reason,
            )
            return mission.to_dict() | {"plan": refresh_plan(mission)}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@router.post("/missions/{mission_id}/gps", dependencies=[Depends(require_operator)])
def update_dispatch_gps(mission_id: str, req: GPSUpdateRequestV2) -> dict[str, Any]:
    """Ingest simulated/authorized GPS coordinates for an active V2 mission."""
    try:
        with mission_write(mission_id):
            mission = dispatch_manager_v2.update_gps(
                mission_id=mission_id,
                lat=req.lat,
                lon=req.lon,
                speed_kmh=req.speed_kmh,
                heading_deg=req.heading_deg,
                source=req.source,
                observed_at=req.observed_at,
                strict_timestamp=True,
            )
            return mission.to_dict() | {"plan": refresh_plan(mission)}
    except Exception as exc:
        raise _handle_domain_error(exc) from exc


@router.post("/clearance-window")
def clearance_window(req: PlanWindow, response: Response) -> dict:
    """Read-only SUMO advice for a T91 plan. No mission mutation or actuator access."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return advisory(req)
    except (OSError, KeyError, ValueError, StopIteration) as exc:
        raise HTTPException(503, "SUMO replay unavailable") from exc


@router.post("/missions/{mission_id}/forecast")
def dispatch_forecast(mission_id: str, req: ForecastRequest) -> dict[str, Any]:
    """Compute advisory arrival windows and phase-conditional deadlines for the active leg."""

    try:
        mission = dispatch_manager_v2.get_mission(mission_id)
        return forecast(
            mission,
            hcmc_graph,
            reservation_manager.get_reservation(mission_id),
            req,
            time.time(),
            camera_read,
        )
    except RouteUnavailableError as exc:
        raise HTTPException(409, "No feasible route for the current leg") from exc
    except (DispatchConflictError, DispatchValidationError, DispatchNotFoundError) as exc:
        raise _handle_domain_error(exc) from exc


@router.get("/missions/{mission_id}/plan")
def get_dispatch_plan(mission_id: str) -> dict:
    try:
        return refresh_plan(dispatch_manager_v2.get_mission(mission_id))
    except DispatchNotFoundError as exc:
        raise _handle_domain_error(exc) from exc


@router.post("/missions/{mission_id}/plan", dependencies=[Depends(require_operator)])
def update_dispatch_plan(mission_id: str, event: PlanEvent) -> dict:
    try:
        with mission_write(mission_id):
            return refresh_plan(dispatch_manager_v2.get_mission(mission_id), event)
    except (DispatchConflictError, DispatchValidationError, DispatchNotFoundError) as exc:
        raise _handle_domain_error(exc) from exc


@readiness_router.get("/readiness/{mission_id}")
def get_corridor_readiness(mission_id: str) -> dict:
    return get_dispatch_plan(mission_id)["readiness"]
