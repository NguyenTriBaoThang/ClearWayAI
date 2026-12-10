"""ClearWayAI V2 GIS Routing & Map Matching Router (T63)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from controller.mission.dispatch_mission import DispatchValidationError
from controller.routing.gis_router import (
    OSM_ODBL_ATTRIBUTION,
    HCMCRoadGraph,
    RouteReservationManager,
    RouteUnavailableError,
)

router = APIRouter(prefix="/api/v2/routing", tags=["Routing V2"])

hcmc_graph = HCMCRoadGraph()
reservation_manager = RouteReservationManager(hcmc_graph)


class RouteRequestV2(BaseModel):
    origin_lat: float
    origin_lon: float
    dest_lat: float
    dest_lon: float
    vehicle_width_m: float = Field(default=2.1, gt=0.0)
    vehicle_height_m: float = Field(default=2.8, gt=0.0)
    route_version: int = Field(default=1, ge=1)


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


@router.post("/reroute")
def evaluate_hysteresis_reroute(req: RerouteRequestV2) -> dict[str, Any]:
    """Evaluate hysteresis reroute with operator confirmation and safe reservation release."""
    try:
        return reservation_manager.evaluate_reroute(
            mission_id=req.mission_id,
            current_lat=req.current_lat,
            current_lon=req.current_lon,
            dest_lat=req.dest_lat,
            dest_lon=req.dest_lon,
            operator_confirmed=req.operator_confirmed,
            vehicle_width_m=req.vehicle_width_m,
            vehicle_height_m=req.vehicle_height_m,
        )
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
