"""ClearWayAI V2 GIS Routing & Map Matching Router (T63)."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from apps.api.src.dispatch_access import require_operator
from apps.api.src.dispatch_runtime import (
    dispatch_manager_v2,
    hcmc_graph,
    planner,
    refresh_plan,
    reservation_manager,
)
from controller.mission.dispatch_mission import DispatchValidationError, MissionLeg
from controller.routing.corridor_graph import build_corridor
from controller.routing.gis_router import (
    OSM_ODBL_ATTRIBUTION,
    RouteUnavailableError,
    haversine_meters,
)

router = APIRouter(prefix="/api/v2/routing", tags=["Routing V2"])


class RouteRequestV2(BaseModel):
    origin_lat: float
    origin_lon: float
    dest_lat: float
    dest_lon: float
    vehicle_width_m: float = Field(default=2.1, gt=0.0)
    vehicle_height_m: float = Field(default=2.8, gt=0.0)
    route_version: int = Field(default=1, ge=1)


class CorridorRequestV2(RouteRequestV2):
    buffer_m: float = Field(default=250.0, gt=0, le=10000)


class MapMatchRequestV2(BaseModel):
    lat: float
    lon: float
    active_route_edges: list[str] | None = None
    off_route_threshold_m: float = Field(default=50.0, gt=0.0)


class RerouteRequestV2(BaseModel):
    mission_id: str
    current_lat: float
    current_lon: float
    dest_lat: float
    dest_lon: float
    operator_confirmed: bool = False
    vehicle_width_m: float = Field(default=2.1, gt=0.0)
    vehicle_height_m: float = Field(default=2.8, gt=0.0)


@router.post("/route")
def compute_gis_route(req: RouteRequestV2) -> dict[str, Any]:
    """Compute GeoJSON route, turn-by-turn steps, edge IDs, and alternatives."""
    try:
        route = hcmc_graph.compute_route(
            origin_lat=req.origin_lat,
            origin_lon=req.origin_lon,
            dest_lat=req.dest_lat,
            dest_lon=req.dest_lon,
            vehicle_width_m=req.vehicle_width_m,
            vehicle_height_m=req.vehicle_height_m,
            route_version=req.route_version,
        )
        return route.to_dict()
    except DispatchValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except RouteUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/corridor")
def get_route_corridor(req: CorridorRequestV2) -> dict[str, Any]:
    """Export a read-only corridor, with the scene at the route's snapped destination."""
    try:
        route = hcmc_graph.compute_route(**req.model_dump(exclude={"buffer_m"}))
        scene = hcmc_graph.nearest_node(req.dest_lat, req.dest_lon)
        corridor = build_corridor(
            hcmc_graph,
            route,
            scene.node_id,
            req.buffer_m,
            req.vehicle_width_m,
            req.vehicle_height_m,
        )
        offset = haversine_meters(req.dest_lat, req.dest_lon, scene.lat, scene.lon)
        corridor["scene_snap_distance_m"] = offset
        if offset > 50:
            corridor["manual_review"].append(
                {"node_id": scene.node_id, "reason": "SCENE_SNAP_UNKNOWN"}
            )
        return corridor
    except DispatchValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RouteUnavailableError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/match")
def map_match_gps_point(req: MapMatchRequestV2) -> dict[str, Any]:
    """Map-match a raw GPS point onto the directed HCMC road graph."""
    try:
        res = hcmc_graph.map_match_gps(
            lat=req.lat,
            lon=req.lon,
            active_route_edges=req.active_route_edges,
            off_route_threshold_m=req.off_route_threshold_m,
        )
        return res.to_dict()
    except DispatchValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


@router.post("/reroute", dependencies=[Depends(require_operator)])
def evaluate_hysteresis_reroute(req: RerouteRequestV2) -> dict[str, Any]:
    """Evaluate hysteresis reroute with operator confirmation and safe reservation release."""
    try:
        with planner.lock:
            mission = (
                dispatch_manager_v2.get_mission(req.mission_id)
                if req.mission_id in planner.plans
                else None
            )
            if mission and mission.inactive_leg_reason(time.time()):
                refresh_plan(mission)
                raise HTTPException(409, "No active dispatch leg")
            if mission:
                target = (
                    mission.scene
                    if mission.current_leg == MissionLeg.DISPATCH_TO_SCENE
                    else mission.hospital
                )
                if target is None or hcmc_graph.nearest_node(
                    target.lat, target.lon
                ) != hcmc_graph.nearest_node(req.dest_lat, req.dest_lon):
                    raise HTTPException(409, "Reroute destination does not match the dispatch leg")
            result = reservation_manager.evaluate_reroute(
                mission_id=req.mission_id,
                current_lat=req.current_lat,
                current_lon=req.current_lon,
                dest_lat=req.dest_lat,
                dest_lon=req.dest_lon,
                operator_confirmed=req.operator_confirmed,
                vehicle_width_m=req.vehicle_width_m,
                vehicle_height_m=req.vehicle_height_m,
                initial_version=mission.route_version if mission else 1,
            )
            if mission:
                refresh_plan(mission)
            return result
    except DispatchValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except RouteUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/graph/attribution")
def get_graph_attribution() -> dict[str, Any]:
    """Return OSM ODbL attribution, graph version, and SUMO edge mapping summary."""
    sumo_mapped = sum(1 for e in hcmc_graph.edges.values() if e.sumo_edge_id is not None)
    return {
        "graph_version": hcmc_graph.graph_version,
        "attribution": OSM_ODBL_ATTRIBUTION,
        "total_nodes": len(hcmc_graph.nodes),
        "total_directed_edges": len(hcmc_graph.edges),
        "sumo_mapped_edges": sumo_mapped,
        "signalized_edges": sum(1 for e in hcmc_graph.edges.values() if e.has_traffic_signal),
        "camera_covered_edges": sum(1 for e in hcmc_graph.edges.values() if e.has_camera),
    }
