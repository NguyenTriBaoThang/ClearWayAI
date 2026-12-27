"""Versioned, advisory-only travel and phase-clearance predictions for dispatch legs."""

from __future__ import annotations

import hashlib
import math
import sys
from datetime import datetime, timezone
from typing import Annotated, Literal

if sys.version_info >= (3, 11):
    from datetime import UTC
else:
    UTC = timezone.utc

from pydantic import Field, model_validator

from ai.clearance.dispatch_prediction import (
    PLAN,
    Record,
    Seconds,
    TrafficSample,
    calibration,
    clearance,
    unavailable,
)
from controller.mission.dispatch_mission import DispatchConflictError, DispatchMissionV2, MissionLeg
from controller.routing.corridor_graph import mapped_sumo_edge, sumo_topology
from controller.routing.gis_router import (
    HCMCRoadGraph,
    RoadEdge,
    SoftRouteReservation,
    _point_to_segment_distance_m,
    haversine_meters,
)
from controller.routing.traffic_route import EdgeTraffic, edge_eta, turn_seconds
from controller.scheduler.uncertainty import deadline_window


class TravelTime(Record):
    observed_at: float
    seconds: Annotated[float, Field(gt=0)]
    uncertainty_s: Seconds


class EdgeInputs(Record):
    plan_id: str | None = None
    history: list[TrafficSample] = Field(default_factory=list, max_length=5)
    camera_id: str | None = None
    travel_time: TravelTime | None = None
    traffic: EdgeTraffic | None = None

    @model_validator(mode="after")
    def consistent(self):
        if self.traffic and (self.travel_time or self.camera_id):
            raise ValueError("Choose one source of edge travel times")
        if self.camera_id and self.history:
            raise ValueError("Choose SUMO observations or one catalog camera")
        if any(
            b.timestamp <= a.timestamp for a, b in zip(self.history, self.history[1:], strict=False)
        ):
            raise ValueError("History must be strictly chronological")
        return self


class ForecastRequest(Record):
    route_version: Annotated[int, Field(ge=1)]
    edges: dict[str, EdgeInputs] = Field(default_factory=dict, max_length=100)
    transition_s: Seconds
    buffer_s: Seconds
    gps_uncertainty_m: Annotated[float, Field(ge=0)] = 10
    source: Literal["SUMO", "SIMULATED_DISPATCH"] = "SIMULATED_DISPATCH"


def blend_gps_speed(
    length_m: float, duration_s: float, spread_s: float, speed_kmh: float
) -> tuple[float, float]:
    blended = 0.5 * (length_m / duration_s + speed_kmh / 3.6)
    adjusted = length_m / blended
    return adjusted, spread_s + abs(duration_s - adjusted)


def edge_position(edge: RoadEdge, lat: float, lon: float) -> tuple[float, float]:
    """Distance from GPS to the polyline and fractional progress along its directed geometry."""
    offset, along, total = float("inf"), 0.0, 0.0
    for (ax, ay), (bx, by) in zip(edge.geometry, edge.geometry[1:], strict=False):
        distance, sy, sx = _point_to_segment_distance_m(lat, lon, ay, ax, by, bx)
        if distance < offset:
            offset, along = distance, total + haversine_meters(ay, ax, sy, sx)
        total += haversine_meters(ay, ax, by, bx)
    return offset, min(1.0, along / total) if total else 0.0


def active_dispatch_route(
    mission: DispatchMissionV2,
    graph: HCMCRoadGraph,
    reservation: SoftRouteReservation | None,
    now: float,
) -> tuple[list[str], int, str, str]:
    second = mission.current_leg == MissionLeg.SCENE_TO_HOSPITAL
    origin, target = (
        (mission.scene, mission.hospital) if second else (mission.origin, mission.scene)
    )
    if target is None or mission.inactive_leg_reason(now):
        raise DispatchConflictError("No active dispatch leg")
    version = mission.route_version
    target_node = graph.nearest_node(target.lat, target.lon)
    leg_started = next(
        (
            event.timestamp
            for event in reversed(mission.audit_trail)
            if event.event_type == "LEG_2_INITIATED"
        ),
        mission.created_at,
    )
    if (
        reservation
        and reservation.created_at >= leg_started
        and reservation.route_version >= version
    ):
        if reservation.created_at + reservation.ttl_sec <= now:
            raise DispatchConflictError("Route reservation expired")
        path = reservation.reserved_edges
        if (
            any(eid not in graph.edges for eid in path)
            or (path and graph.edges[path[-1]].to_node != target_node.node_id)
            or (not path and graph.nearest_node(origin.lat, origin.lon) != target_node)
        ):
            raise DispatchConflictError("Reserved route does not match the active leg")
        version = reservation.route_version
        route_id = reservation.route_id
    else:
        path = graph.compute_route(
            origin.lat, origin.lon, target.lat, target.lon, route_version=version
        ).edge_ids
        # A closure can change the computed path before a T63 reservation exists.
        fingerprint = hashlib.sha256("\0".join(path).encode()).hexdigest()[:16]
        route_id = f"{mission.mission_id}/{mission.current_leg.value}/{version}/{fingerprint}"
    return path, version, route_id, target_node.node_id


def forecast(
    mission: DispatchMissionV2,
    graph: HCMCRoadGraph,
    reservation: SoftRouteReservation | None,
    req: ForecastRequest,
    now: float,
    camera_read=None,
) -> dict:
    path, version, route_id, _ = active_dispatch_route(mission, graph, reservation, now)
    if req.route_version != version or set(req.edges) - set(path):
        raise DispatchConflictError(
            "Inputs do not match the current route version and directed edges"
        )
    gps = mission.current_gps
    result: dict = {
        "mission_id": mission.mission_id,
        "leg": mission.current_leg.value,
        "route_version": version,
        "route_id": route_id,
        "graph_version": graph.graph_version,
        "as_of": now,
        "mode": mission.mode,
        "transition_s": req.transition_s,
        "buffer_s": req.buffer_s,
        "eta_interval_method": "EDGE_TRAVEL_AND_GPS_SENSITIVITY",
        "gps_source": gps.source if gps else None,
        "gps_timestamp": gps.timestamp if gps else None,
        "real_actuator_permitted": False,
        "status": "OK",
        "edges": [],
    }
    reason = None
    if not gps or not 0 <= now - gps.timestamp <= 15:
        reason = "GPS_STALE_OR_MISSING"
    elif mission.mode not in {"SIMULATION", "DEMO_FIXTURE"} or gps.source not in {
        "SIMULATED_GPS",
        "SIMULATED_DISPATCH",
    }:
        reason = "GPS_SOURCE_UNVERIFIED"
    elif (
        not all(math.isfinite(v) for v in (gps.speed_kmh, gps.lat, gps.lon)) or gps.speed_kmh > 180
    ):
        reason = "GPS_INVALID"
    elif any(graph.edges[e].closed for e in path):
        reason = "ROUTE_CLOSED"
    current = 0
    progress = offset = 0.0
    if path and not reason and gps:
        # On a shared endpoint prefer the outgoing directed route edge.
        positions = [edge_position(graph.edges[e], gps.lat, gps.lon) for e in path]
        current = min(range(len(path)), key=lambda i: (round(positions[i][0], 2), -i))
        offset, progress = positions[current]
        if offset > 50 or req.gps_uncertainty_m > 50:
            reason = "GPS_MATCH_UNCERTAIN"
    result["status"] = reason or ("COINCIDENT" if not path else "OK")
    elapsed = lower = upper = 0.0
    distance_to_junction = 0.0
    network_ids, signals = sumo_topology()
    mapped = [mapped_sumo_edge(graph.edges[eid], network_ids) for eid in path]
    snapshot = reservation.traffic if reservation and reservation.route_id == route_id else {}
    dynamic = bool(snapshot) or any(e.traffic for e in req.edges.values())
    for i, eid in enumerate(path):
        edge = graph.edges[eid]
        evidence = req.edges.get(eid, EdgeInputs())
        reading = evidence.traffic or snapshot.get(eid)
        components = edge_eta(edge, reading, now)
        locked = edge_eta(edge, snapshot[eid], now) if eid in snapshot else components
        next_edge = mapped[i + 1] if i + 1 < len(path) else None
        movement = (mapped[i] or "", next_edge or "")
        row: dict = {
            "edge_id": eid,
            "sumo_edge_id": mapped[i],
            "sumo_signal_id": signals.get(movement),
            "junction_id": edge.to_node,
            "plan_id": evidence.plan_id,
            "travel_components": components,
            "eta_entry_s": None,
            "eta_s": None,
            "eta_lower_s": None,
            "eta_upper_s": None,
            "distance_to_junction_m": None,
            "eta_startup_margin_s": None,
            "trigger_in_s": None,
            "deadline_at": None,
            "clearance": None,
            "status": reason or "UPCOMING",
        }
        result["edges"].append(row)
        if reason or not gps:
            continue
        if i < current:
            row["status"] = "PASSED"
            continue
        fraction = 1 - progress if i == current else 1.0
        distance_to_junction += edge.length_m * fraction
        row["distance_to_junction_m"] = distance_to_junction
        duration = edge.length_m / (edge.free_flow_speed_kmh / 3.6)
        spread = 0.35 * duration
        basis = "GRAPH_FREE_FLOW"
        if dynamic:
            if any(
                c["eta_s"] is None
                or c["storage_free"] == 0
                or (i == len(path) - 1 and not c["scene_access"])
                for c in (components, locked)
            ):
                reason = "ROUTE_BLOCKED"
            else:
                duration, spread, basis = (
                    components["eta_s"],
                    components["uncertainty_s"],
                    components["basis"],
                )
        travel = evidence.travel_time
        if travel and 0 <= now - travel.observed_at <= 30:
            duration, spread, basis = travel.seconds, travel.uncertainty_s, "EDGE_TRAVEL_TIME"
        elif travel:
            basis = "GRAPH_FREE_FLOW_STALE_TRAVEL_TIME"
        samples = evidence.history
        source: str = req.source
        quality = None
        if evidence.camera_id:
            source = "CAMERA"
            meta = camera_read(evidence.camera_id) if camera_read else None
            traffic = (meta or {}).get("traffic_observation", {})
            metrics = (meta or {}).get("congestion", {})
            captured = traffic.get("captured_at")
            if not (
                traffic.get("quality") == "USABLE"
                and metrics.get("freshness") == "FRESH"
                and traffic.get("edge_id") == eid
                and captured
                and 0 <= (datetime.fromtimestamp(now, UTC) - captured).total_seconds() <= 10
            ):
                quality = "CAMERA_UNAVAILABLE_OR_STALE"
            else:
                row["camera_roi"] = {
                    "source": evidence.camera_id,
                    "observed_at": captured.timestamp(),
                    "count": metrics.get("count"),
                    "visible_area_m2": metrics.get("visible_area_m2"),
                    "occupancy_proxy": metrics.get("occupancy_proxy"),
                }
                samples = [
                    TrafficSample(
                        timestamp=min(captured.timestamp(), now),
                        queue_length_m=metrics.get("queue_length_m"),
                        approach_occupancy=metrics.get("occupancy_proxy"),
                    )
                ]
                speed = metrics.get("speed_kmh")
                if speed is not None and basis != "EDGE_TRAVEL_TIME":
                    if speed < 1:
                        reason = "STATIONARY_TRAFFIC_TRAVEL_TIME_UNKNOWN"
                    else:
                        duration = edge.length_m / (speed / 3.6)
                        spread = duration * 0.5
                        basis = "T69_CALIBRATED_SPEED"
        row["traffic_source"] = source
        row["traffic_timestamp"] = samples[-1].timestamp if samples else None
        if reason:
            result["status"] = row["status"] = reason
            row["eta_entry_s"] = elapsed
            continue
        if i == current and gps.source == "SIMULATED_GPS" and (not dynamic or gps.speed_kmh > 0):
            # Blend current EV speed with the expected speed for this edge.
            duration, spread = blend_gps_speed(edge.length_m, duration, spread, gps.speed_kmh)
            basis += "+GPS_SPEED"
        row["eta_entry_s"] = elapsed
        delay = 0.0
        if dynamic:
            delay = turn_seconds(graph.edges[path[i - 1]] if i > current else None, edge)
            if i == len(path) - 1:
                delay += components["access_delay_s"]
        row["movement_delay_s"] = delay
        elapsed += duration * fraction + delay
        lower += max(0, duration - spread) * fraction + delay
        upper += (duration + spread) * fraction + delay
        position_error = (
            (offset + req.gps_uncertainty_m) * duration / edge.length_m if i == current else 0
        )
        lower = max(0, lower - position_error - (now - gps.timestamp if i == current else 0))
        upper += position_error
        row.update(eta_s=elapsed, eta_lower_s=lower, eta_upper_s=upper, eta_basis=basis)
        if evidence.plan_id:
            if evidence.plan_id == PLAN and (
                signals.get(movement) != "node_a" or movement != ("edge_west_to_a", "edge_a_to_b")
            ):
                quality = "UNCONFIRMED_PHASE_MOVEMENT"
            pred = (
                unavailable(quality)
                if quality
                else clearance(samples, source, mapped[i], evidence.plan_id, now)
            )
            row["clearance"] = pred
            if pred["upper_s"] is not None:
                if (
                    basis == "GRAPH_FREE_FLOW+GPS_SPEED"
                    and gps.speed_kmh <= 5
                    and 0 < edge.length_m * fraction <= 30
                ):
                    startup = calibration().get("eta_probe", {}).get("startup_margin_s")
                    if (
                        isinstance(startup, (float, int))
                        and math.isfinite(startup)
                        and startup >= 0
                    ):
                        upper += startup
                        row.update(eta_upper_s=upper, eta_startup_margin_s=startup)
                window = deadline_window(lower, upper, pred, req.transition_s, req.buffer_s)
                trigger = window["trigger_in_s"]
                if trigger is not None:
                    row.update(trigger_in_s=trigger, deadline_at=now + trigger)
    return result
