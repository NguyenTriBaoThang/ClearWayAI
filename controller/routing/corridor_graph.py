"""Read-only corridor layers derived from a T63 route and its offline road network."""

from __future__ import annotations

import heapq
import xml.etree.ElementTree as ET
from collections import defaultdict
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Any

from controller.mission.dispatch_mission import DispatchValidationError
from controller.routing.gis_router import HCMCRoadGraph, RoadEdge, RouteResultV2, haversine_meters

SUMO_NETWORK = Path(__file__).resolve().parents[2] / "simulation/sumo/corridor_4node.net.xml"
QUEUED_VEHICLE_SPACE_M = 7.5


@lru_cache(maxsize=1)
def sumo_topology() -> tuple[set[str], dict[tuple[str, str], str]]:
    network = ET.parse(SUMO_NETWORK).getroot()
    return (
        {e.attrib["id"] for e in network.findall("edge")},
        {
            (c.attrib["from"], c.attrib["to"]): c.attrib["tl"]
            for c in network.findall("connection")
            if c.get("tl")
        },
    )


def mapped_sumo_edge(edge: RoadEdge, network_ids: set[str]) -> str | None:
    candidate = edge.sumo_edge_id
    # T63 denotes the reverse direction with a minus sign. The bundled SUMO
    # fixture names its reverse edges explicitly, including the two boundaries.
    reverse = {
        "-edge_a_to_b": "edge_b_to_a",
        "-edge_b_to_c": "edge_c_to_b",
        "-edge_c_to_d": "edge_d_to_c",
        "-edge_d_to_east": "edge_east_to_d",
    }
    mapped = reverse.get(candidate or "", candidate)
    return mapped if mapped in network_ids else None


def _partial_geometry(edge: RoadEdge, distance: float, backward: bool) -> list:
    """Clip the near end of the polyline, preserving its original travel direction."""
    coords = list(reversed(edge.geometry)) if backward else edge.geometry
    if distance >= edge.length_m:
        return list(edge.geometry)
    lengths = [haversine_meters(a[1], a[0], b[1], b[0]) for a, b in pairwise(coords)]
    remaining = sum(lengths) * distance / edge.length_m
    points = [coords[0]]
    for (a, b), length in zip(pairwise(coords), lengths, strict=True):
        if remaining < length:
            t = remaining / length
            points.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
            break
        points.append(b)
        remaining -= length
    return list(reversed(points)) if backward else points


def _buffer(
    graph: HCMCRoadGraph, seeds: list[str], neighbors: dict[str, list[str]], budget: float
) -> dict[str, float]:
    """Shortest network distance to each edge entrance (or exit for approach)."""
    queue = [(0.0, eid) for eid in seeds]
    heapq.heapify(queue)
    covered = {}
    while queue:
        distance, eid = heapq.heappop(queue)
        if eid in covered:
            continue
        length = graph.edges[eid].length_m
        covered[eid] = min(length, budget - distance)
        if distance + length < budget:
            for other in neighbors[eid]:
                heapq.heappush(queue, (distance + length, other))
    return covered


def build_corridor(
    graph: HCMCRoadGraph,
    route: RouteResultV2,
    scene_node: str,
    buffer_m: float,
    width_m: float,
    height_m: float,
) -> dict[str, Any]:
    return build_corridor_for_path(
        graph,
        route.edge_ids,
        scene_node,
        buffer_m,
        width_m,
        height_m,
        route_id=route.route_id,
        version=route.route_version,
        timestamp=route.timestamp,
        attribution=route.attribution,
        alternatives=route.alternatives,
    )


def build_corridor_for_path(
    graph: HCMCRoadGraph,
    path: list[str],
    scene_node: str,
    buffer_m: float,
    width_m: float,
    height_m: float,
    *,
    route_id: str,
    version: int,
    timestamp: float,
    attribution: str,
    alternatives: list[dict],
) -> dict[str, Any]:
    if scene_node not in graph.nodes or buffer_m <= 0:
        raise DispatchValidationError(
            "A known scene node and positive network buffer are required."
        )
    scene = graph.nodes[scene_node]
    edges = graph.edges
    usable = {
        eid
        for eid, e in edges.items()
        if not e.closed and width_m <= e.max_width_m and height_m <= e.max_height_m
    }
    outgoing: dict[str, list[str]] = defaultdict(list)
    incoming: dict[str, list[str]] = defaultdict(list)
    for eid in sorted(usable):
        outgoing[edges[eid].from_node].append(eid)
        incoming[edges[eid].to_node].append(eid)
    forward: dict[str, list[str]] = defaultdict(list)
    backward: dict[str, list[str]] = defaultdict(list)
    for eid in sorted(usable):
        e = edges[eid]
        for other in outgoing[e.to_node]:
            # A return along the same street requires explicit U-turn evidence.
            dest = edges[other]
            if (eid, other) in graph.prohibited_turns or (
                dest.to_node == e.from_node and dest.osm_way_id == e.osm_way_id
            ):
                continue
            forward[eid].append(other)
            backward[other].append(eid)

    if any(eid not in usable for eid in path) or any(
        b not in forward[a] for a, b in pairwise(path)
    ):
        raise DispatchValidationError("Route contains an inaccessible edge or disconnected turn.")
    if path and edges[path[-1]].to_node != scene_node:
        raise DispatchValidationError("Scene must be the arrival node of this route.")
    orders: dict[str, list[int]] = defaultdict(list)
    for i, eid in enumerate(path):
        orders[eid].append(i)
    roles: dict[str, set[str]] = defaultdict(set)
    for eid in path:
        roles[eid].add("route")
        for other in backward[eid]:
            if other not in orders:
                roles[other].add("feeder")
        for other in forward[eid]:
            if other not in orders:
                roles[other].add("exit")
    for alt in alternatives:
        for eid in alt["edge_ids"]:
            if eid not in orders:
                roles[eid].add("alternative")

    features: list[dict[str, Any]] = []

    def feature(layer: str, kind: str, coords: list, **properties: Any) -> None:
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": kind, "coordinates": coords},
                "properties": {"layer": layer, **properties},
            }
        )

    review = []
    exit_seeds = forward[path[-1]] if path else outgoing[scene_node]
    if not exit_seeds:
        review.append({"node_id": scene_node, "reason": "NO_FEASIBLE_EXIT"})
    if not path:
        review.append({"node_id": scene_node, "reason": "NO_APPROACH_ROUTE"})
    for layer, seeds, neighbors in (
        ("approach", incoming[scene_node], backward),
        ("egress", exit_seeds, forward),
    ):
        for eid, meters in _buffer(graph, seeds, neighbors, buffer_m).items():
            roles[eid].add(layer)
            feature(
                layer,
                "LineString",
                _partial_geometry(edges[eid], meters, layer == "approach"),
                edge_id=eid,
                length_m=meters,
            )

    network_ids, signals = sumo_topology()
    mapping = {eid: mapped_sumo_edge(edges[eid], network_ids) for eid in sorted(roles)}
    nodes = {scene_node}
    movements = []
    for eid in sorted(roles):
        e = edges[eid]
        nodes.update((e.from_node, e.to_node))
        controllable = []
        for other in forward[eid]:
            if other not in roles:
                continue
            signal = signals.get((mapping[eid] or "", mapping[other] or ""))
            controlled = bool(e.has_traffic_signal and graph.nodes[e.to_node].signalized and signal)
            if controlled:
                controllable.append(other)
            movements.append(
                {
                    "from_edge": eid,
                    "to_edge": other,
                    "via": e.to_node,
                    "sumo_signal_id": signal if controlled else None,
                }
            )
        feature(
            "edge",
            "LineString",
            e.geometry,
            edge_id=eid,
            name=e.name,
            from_node=e.from_node,
            to_node=e.to_node,
            roles=sorted(roles[eid]),
            route_order=orders.get(eid, []),
            sumo_edge_id=mapping[eid],
            state="UNKNOWN",
            camera_coverage="FIXTURE_COVERED" if e.has_camera else "NO_KNOWN_COVERAGE",
            storage_estimate_vehicles=int(e.length_m // QUEUED_VEHICLE_SPACE_M) * e.lanes,
            controllable_movements=controllable,
        )

    for nid in sorted(nodes):
        node = graph.nodes[nid]
        coords = [node.lon, node.lat]
        feature(
            "junction",
            "Point",
            coords,
            node_id=nid,
            name=node.name,
            signalized=node.signalized,
            crossing_status="UNKNOWN" if node.crossings is None else "MAPPED",
        )
        if node.crossings is None:
            review.append({"node_id": nid, "reason": "CROSSINGS_UNKNOWN"})
        else:
            for crossing in node.crossings:
                feature("crossing", "Point", list(crossing), node_id=nid)
    feature(
        "scene",
        "Point",
        [scene.lon, scene.lat],
        node_id=scene_node,
        name=scene.name,
        exit_status="AVAILABLE_IN_FIXTURE" if exit_seeds else "UNKNOWN",
    )
    return {
        "type": "FeatureCollection",
        "features": features,
        "mode": "OFFLINE_FIXTURE",
        "source": graph.graph_version,
        "attribution": attribution,
        "timestamp": timestamp,
        "route_id": route_id,
        "route_version": version,
        "buffer_m": buffer_m,
        "movements": movements,
        "alternative_paths": [alt["edge_ids"] for alt in alternatives],
        "sumo_mapping": mapping,
        "manual_review": review,
    }
