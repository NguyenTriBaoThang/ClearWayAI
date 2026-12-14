"""Read-only, deterministic routing costs for the local T63 directed graph."""

from __future__ import annotations

import math

from pydantic import BaseModel, ConfigDict, Field

from controller.mission.dispatch_mission import DispatchValidationError
from controller.routing.gis_router import (
    HCMCRoadGraph,
    RoadEdge,
    RouteUnavailableError,
    SoftRouteReservation,
)


class EdgeTraffic(BaseModel):
    """One timestamped snapshot of edge aggregates and/or explicit simulation inputs."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    observed_at: float = Field(ge=0)
    aggregate_s: float | None = Field(default=None, gt=0, le=7200)
    aggregate_samples: int = Field(default=0, ge=0)
    aggregate_usable: bool = False
    simulated_kmh: float | None = Field(default=None, ge=0, le=180)
    uncertainty_s: float | None = Field(default=None, ge=0, le=7200)
    storage_free: float | None = Field(default=None, ge=0, le=1)
    closed: bool = False
    scene_access: bool = True
    access_delay_s: float = Field(default=0, ge=0, le=600)


def edge_eta(edge: RoadEdge, sample: EdgeTraffic | None, now: float):
    free = 3.6 * edge.length_m / edge.free_flow_speed_kmh
    fresh = sample is not None and 0 <= now - sample.observed_at <= 30
    reading = sample if fresh else None
    aggregate = (
        reading.aggregate_s
        if reading and reading.aggregate_usable and reading.aggregate_samples >= 3
        else None
    )
    speed = reading.simulated_kmh if reading else None
    simulated = 3.6 * edge.length_m / speed if speed is not None and speed >= 1 else None
    seconds: float | None
    if aggregate is not None:
        basis, seconds, spread = "OBSERVED_AGGREGATE", aggregate, 0.2 * aggregate
    elif speed is not None:
        # A stationary simulated link has no traversable travel-time estimate.
        basis, seconds, spread = "SIMULATED_SPEED", simulated, 0.25 * (simulated or 0)
    else:
        basis, seconds, spread = "FREE_FLOW_FALLBACK", free, 0.5 * free
    if reading and reading.uncertainty_s is not None and basis != "FREE_FLOW_FALLBACK":
        spread = reading.uncertainty_s
    if edge.closed or (sample and sample.closed):
        seconds, basis = None, "CLOSED"
    return {
        "edge_id": edge.edge_id,
        "free_flow_s": free,
        "observed_aggregate_s": aggregate,
        "simulated_kmh": speed,
        "simulated_s": simulated,
        "basis": basis,
        "observed_at": sample.observed_at if sample else None,
        "quality": "MISSING"
        if sample is None
        else "STALE_OR_FUTURE"
        if not fresh
        else "NO_VALID_SPEED"
        if basis == "FREE_FLOW_FALLBACK"
        else "FRESH",
        "eta_s": seconds,
        "uncertainty_s": spread if seconds is not None else None,
        "lower_s": max(0.0, seconds - spread) if seconds is not None else None,
        "upper_s": seconds + spread if seconds is not None else None,
        "storage_free": reading.storage_free if reading else None,
        "scene_access": sample.scene_access if sample else True,
        "access_delay_s": reading.access_delay_s if reading else 0.0,
    }


def turn_seconds(previous: RoadEdge | None, edge: RoadEdge) -> float:
    if previous is None:
        return 0.0

    def angle(pair):
        (x, y), (u, v) = pair
        return math.atan2(v - y, (u - x) * math.cos(math.radians(y)))

    change = (math.degrees(angle(edge.geometry[:2]) - angle(previous.geometry[-2:])) + 180) % 360
    degrees = abs(change - 180)
    return 20.0 if degrees >= 150 else 6.0 if degrees >= 35 else 0.0


def compare(
    graph: HCMCRoadGraph,
    start: str,
    end: str,
    traffic: dict[str, EdgeTraffic],
    now: float,
    width: float = 2.1,
    height: float = 2.8,
    current: list[str] | None = None,
    scene_node: str | None = None,
):
    if start not in graph.nodes or end not in graph.nodes or set(traffic) - graph.edges.keys():
        raise DispatchValidationError("Unknown directed link or node")
    if not math.isfinite(now) or now < 0:
        raise DispatchValidationError("Invalid routing clock")
    estimates = {k: edge_eta(edge, traffic.get(k), now) for k, edge in graph.edges.items()}
    forbidden = frozenset(
        k
        for k, e in estimates.items()
        if graph.edges[k].max_width_m < width
        or graph.edges[k].max_height_m < height
        or e["eta_s"] is None
        or e["storage_free"] == 0
        or (
            not e["scene_access"]
            and (
                graph.edges[k].to_node == end
                or scene_node in (graph.edges[k].from_node, graph.edges[k].to_node)
            )
        )
    )

    def components(prev, edge):
        e = estimates[edge.edge_id]
        storage = e["storage_free"]
        return {
            "turn_s": turn_seconds(graph.edges[prev] if prev else None, edge),
            "storage_penalty_s": 30 * (1 - storage) ** 2 if storage is not None else 0.0,
            "scene_access_s": e["access_delay_s"] if edge.to_node == end else 0.0,
        }

    def travel(prev, edge):
        return estimates[edge.edge_id]["eta_s"] + sum(components(prev, edge).values())

    def describe(edges):
        rows = []
        prev = None
        for edge in edges:
            rows.append({**estimates[edge.edge_id], **components(prev, edge)})
            prev = edge.edge_id
        delay = sum(r["turn_s"] + r["scene_access_s"] for r in rows)
        return {
            "edge_ids": [e.edge_id for e in edges],
            "distance_m": sum(e.length_m for e in edges),
            "free_flow_s": sum(r["free_flow_s"] for r in rows),
            "eta_s": delay + sum(r["eta_s"] for r in rows),
            "lower_s": delay + sum(r["lower_s"] for r in rows),
            "upper_s": delay + sum(r["upper_s"] for r in rows),
            "cost_s": sum(r["storage_penalty_s"] for r in rows)
            + delay
            + sum(r["eta_s"] for r in rows),
            "steps": rows,
        }

    def path(fn):
        found = graph._dijkstra(start, end, width, height, cost_fn=fn, excluded=forbidden)
        return describe(found[0]) if found else None

    existing = None
    if current:
        suffix = next(
            (current[i:] for i, k in enumerate(current) if graph.edges[k].from_node == start), []
        )
        if (
            suffix
            and not forbidden.intersection(suffix)
            and not graph.prohibited_turns.intersection(zip(suffix, suffix[1:], strict=False))
        ):
            existing = describe([graph.edges[k] for k in suffix])
    primary = path(travel)
    if primary is None:
        raise RouteUnavailableError("No feasible route with current closures, storage and access")
    alternative = graph.alternative(
        start, end, width, height, primary["edge_ids"], cost_fn=travel, excluded=forbidden
    )
    return {
        "source": graph.graph_version,
        "mode": "SIMULATION",
        "as_of": now,
        "start": start,
        "destination": end,
        "excluded_edges": sorted(forbidden),
        "current": existing,
        "shortest": path(lambda _, edge: edge.length_m),
        "free_flow": path(lambda _, edge: estimates[edge.edge_id]["free_flow_s"]),
        "traffic_aware": primary,
        "alternative": describe(alternative[0]) if alternative else None,
    }


def review_route(
    graph: HCMCRoadGraph,
    lock: SoftRouteReservation,
    start: str,
    end: str,
    traffic: dict[str, EdgeTraffic],
    now: float,
    threshold: int,
    scene_node: str | None = None,
) -> dict:
    """Evaluate a simulated junction fix without committing a new path."""
    node = graph.nodes[start]
    match = graph.map_match_gps(node.lat, node.lon, lock.active_edges)
    try:
        routes = compare(
            graph, start, end, traffic, now, current=lock.active_edges, scene_node=scene_node
        )
    except RouteUnavailableError:
        return {
            "reason": "NO_FEASIBLE_ROUTE",
            "pending": False,
            "ticks": 0,
            "as_of": now,
            "start": start,
            "match": match.to_dict(),
            "current": None,
            "proposed": None,
        }
    proposed, current = routes["traffic_aware"], routes["current"]
    if now >= lock.created_at + lock.ttl_sec:
        reason = "LOCK_EXPIRED"
    elif not current and (
        any(graph.edges[k].from_node == start for k in lock.active_edges)
        or set(routes["excluded_edges"]).intersection(lock.active_edges)
    ):
        reason = "ROUTE_BLOCKED"
    elif not match.on_route or not current:
        reason = "OFF_ROUTE"
    elif (
        proposed["edge_ids"] != current["edge_ids"]
        and proposed["cost_s"] <= 0.9 * current["cost_s"]
    ):
        reason = "CONGESTION"
    else:
        reason = "KEEP_ROUTE"
    previous = lock.review or {}
    same = (
        previous.get("start") == start
        and previous.get("reason") == reason
        and 0 <= now - previous["as_of"] < 15
        and (previous.get("proposed") or {}).get("edge_ids") == proposed["edge_ids"]
    )
    ticks = 0 if reason == "KEEP_ROUTE" else 1 + (previous["ticks"] if same else 0)

    def compact(path):
        return {k: v for k, v in path.items() if k != "steps"} if path else None

    return {
        "as_of": now,
        "start": start,
        "match": match.to_dict(),
        "reason": reason,
        "ticks": ticks,
        "pending": reason in {"LOCK_EXPIRED", "ROUTE_BLOCKED"} or ticks >= threshold,
        "current": compact(current),
        "proposed": compact(proposed),
    }
