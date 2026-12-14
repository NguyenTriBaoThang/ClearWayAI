"""Simulation-only approach, pickup and egress at a mock off-road bay."""

from __future__ import annotations

from controller.mission.dispatch_mission import (
    STOP_RADIUS_M,
    DispatchConflictError,
    DispatchMissionV2,
    DispatchValidationError,
    GeoCoordinate,
    MissionLeg,
)
from controller.routing.gis_router import HCMCRoadGraph, haversine_meters
from controller.routing.traffic_route import compare, edge_eta


def require_scene_access(plan: dict) -> None:
    zone = plan["scene_zone"]
    if (
        plan["status"] != "TRACKING"
        or not zone["stop"]["mock_permitted"]
        or not plan["route_edges"]
        or plan["route_edges"][-1] not in zone["approach"]
    ):
        raise DispatchConflictError("Recheck directed access to the mock bay")


def transport_path(
    mission: DispatchMissionV2,
    graph: HCMCRoadGraph,
    start: GeoCoordinate,
    target: GeoCoordinate,
    now: float,
) -> list[str]:
    """Validate the directed replacement before changing the leg or releasing a lock."""
    origin = graph.nearest_node(start.lat, start.lon)
    end = graph.nearest_node(target.lat, target.lon)
    if end.node_id in mission.unavailable_nodes:
        raise DispatchConflictError("Hospital unavailable for this exercise")
    scene = graph.nearest_node(mission.scene.lat, mission.scene.lon)
    if end in (origin, scene):
        raise DispatchValidationError(
            "Choose a hospital distinct from the scene and current position"
        )
    result = compare(
        graph, origin.node_id, end.node_id, mission.traffic, now, scene_node=scene.node_id
    )
    return result["traffic_aware"]["edge_ids"]


def mission_times(mission: DispatchMissionV2, now: float) -> dict:
    """Report exercise clock intervals only when both audit boundaries exist."""
    trail = mission.audit_trail
    legs: list[dict] = []
    for leg, arrival in zip(MissionLeg, ("ON_SCENE", "RECOVERY"), strict=True):
        events = [e for e in trail if e.leg == leg]
        start = next(
            (
                e.timestamp
                for e in events
                if e.event_type == "STATUS_TRANSITION" and e.to_status == "PASSING"
            ),
            None,
        )
        end = next(
            (
                e.timestamp
                for e in events
                if e.event_type == "STATUS_TRANSITION" and e.to_status == arrival
            ),
            None,
        )
        legs.append(
            {
                "leg": leg.value,
                "departed_at": start,
                "arrived_at": end,
                "travel_s": end - start if start is not None and end is not None else None,
                "reroutes": sum(
                    e.event_type in {"REROUTED_AND_RELEASED", "TRANSPORT_REDIRECTED"}
                    for e in events
                )
                if events
                else None,
            }
        )
    arrival_time = legs[0]["arrived_at"]
    pickup = next((e.timestamp for e in trail if e.event_type == "LEG_2_INITIATED"), None)
    dwell = None
    if arrival_time is not None:
        leave = next(
            (
                e.timestamp
                for e in trail
                if e.from_status == "ON_SCENE" and e.to_status != "ON_SCENE"
            ),
            now,
        )
        dwell = max(0.0, min(leave, mission.expires_at) - arrival_time)
    return {"legs": legs, "pickup_at": pickup, "dwell_s": dwell}


def scene_zone(
    mission: DispatchMissionV2, graph: HCMCRoadGraph, path: list[str], now: float
) -> dict:
    scene = mission.scene
    node = graph.nearest_node(scene.lat, scene.lon)
    approach: list[str] = []
    egress: list[str] = []
    protected: list[str] = []
    for key, edge in graph.edges.items():
        if node.node_id not in (edge.from_node, edge.to_node):
            continue
        protected.append(key)
        sample = edge_eta(edge, mission.traffic.get(key), now)
        if (
            edge.max_width_m < 2.1
            or edge.max_height_m < 2.8
            or sample["eta_s"] is None
            or sample["storage_free"] == 0
            or not sample["scene_access"]
        ):
            continue
        (approach if edge.to_node == node.node_id else egress).append(key)

    hospital = mission.hospital
    return {
        "source": "MOCK_OFF_ROAD_BAY",
        "mode": mission.mode,
        "as_of": now,
        "node_id": node.node_id,
        "stop": {
            "lat": scene.lat,
            "lon": scene.lon,
            "radius_m": STOP_RADIUS_M,
            "mock_permitted": haversine_meters(scene.lat, scene.lon, node.lat, node.lon)
            <= STOP_RADIUS_M
            and bool(approach),
        },
        "fix": mission.stop_check(scene, now),
        "approach": approach,
        "egress": egress,
        "route_access": [k for k in path if k in approach or k in egress],
        "protected_edges": protected,
        "hospital_node": graph.nearest_node(hospital.lat, hospital.lon).node_id
        if hospital
        else None,
        "unavailable_nodes": sorted(mission.unavailable_nodes),
        **mission_times(mission, now),
    }
