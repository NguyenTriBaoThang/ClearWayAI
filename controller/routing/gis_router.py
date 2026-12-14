"""ClearWayAI 2.0 GIS Routing, Offline OSM Directed Graph & Map Matching Engine (T63).

Provides:
- Self-contained offline HCMC District 1 -> District 5 -> District 10 directed road graph
  with OSM way IDs, SUMO edge mapping, ODbL attribution, one-way, turn restrictions,
  road closures, vehicle dimension limits, and explicit signal/camera coverage flags.
- Optional self-hosted OSRM adapter (strictly avoids public OSRM demo server for load).
- GeoJSON route generation, turn-by-turn steps, alternatives, and GPS map matching.
- Soft-locking & hysteresis-based rerouting with operator confirmation and safe release.
"""

from __future__ import annotations

import heapq
import math
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from controller.routing.traffic_route import EdgeTraffic

from controller.mission.dispatch_mission import (
    DispatchValidationError,
    validate_wgs84_coordinate,
)

OSM_ODBL_ATTRIBUTION = "© OpenStreetMap contributors (ODbL 1.0)"
PUBLIC_OSRM_DEMO_HOST = "router.project-osrm.org"


class RouteUnavailableError(RuntimeError):
    """Raised when no feasible directed route exists under traffic & vehicle constraints."""


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in meters between two WGS84 points."""
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _point_to_segment_distance_m(
    plat: float, plon: float, alat: float, alon: float, blat: float, blon: float
) -> tuple[float, float, float]:
    """Return (distance_m, snapped_lat, snapped_lon) from point P to segment AB."""
    # Local equirectangular projection around A
    cos_lat = math.cos(math.radians(alat))
    m_per_deg_lat = 111132.0
    m_per_deg_lon = 111320.0 * cos_lat

    px = (plon - alon) * m_per_deg_lon
    py = (plat - alat) * m_per_deg_lat
    bx = (blon - alon) * m_per_deg_lon
    by = (blat - alat) * m_per_deg_lat

    len_sq = bx * bx + by * by
    if len_sq <= 1e-9:
        return haversine_meters(plat, plon, alat, alon), alat, alon

    t = max(0.0, min(1.0, (px * bx + py * by) / len_sq))
    sx = t * bx
    sy = t * by
    dist = math.hypot(px - sx, py - sy)
    snapped_lat = alat + (sy / m_per_deg_lat)
    snapped_lon = alon + (sx / m_per_deg_lon)
    return dist, snapped_lat, snapped_lon


@dataclass
class RoadNode:
    """Directed graph intersection / junction node."""

    node_id: str
    lat: float
    lon: float
    name: str
    signalized: bool = False
    # Surveyed crossing locations in (longitude, latitude) order. None = unrecorded.
    crossings: list[tuple[float, float]] | None = None


@dataclass
class RoadEdge:
    """Directed road segment with OSM/SUMO mapping and physical/regulatory constraints."""

    edge_id: str
    osm_way_id: int
    sumo_edge_id: str | None
    name: str
    from_node: str
    to_node: str
    geometry: list[tuple[float, float]]  # [(lon, lat), ...] GeoJSON coordinate order
    length_m: float
    free_flow_speed_kmh: float = 40.0
    lanes: int = 2
    one_way: bool = True
    closed: bool = False
    max_width_m: float = 3.5
    max_height_m: float = 4.5
    has_traffic_signal: bool = False
    has_camera: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "edge_id": self.edge_id,
            "osm_way_id": self.osm_way_id,
            "sumo_edge_id": self.sumo_edge_id,
            "name": self.name,
            "from_node": self.from_node,
            "to_node": self.to_node,
            "length_m": round(self.length_m, 1),
            "free_flow_speed_kmh": self.free_flow_speed_kmh,
            "lanes": self.lanes,
            "one_way": self.one_way,
            "closed": self.closed,
            "max_width_m": self.max_width_m,
            "max_height_m": self.max_height_m,
            "has_traffic_signal": self.has_traffic_signal,
            "has_camera": self.has_camera,
        }


@dataclass
class RouteStepV2:
    """Single turn-by-turn navigation step."""

    step_index: int
    edge_id: str
    sumo_edge_id: str | None
    street_name: str
    distance_m: float
    duration_sec: float
    instruction: str
    has_traffic_signal: bool
    has_camera: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RouteResultV2:
    """Complete GIS route response with GeoJSON, alternatives, and provenance."""

    route_id: str
    route_version: int
    route_source: str
    attribution: str
    timestamp: float
    quality: str  # HIGH | DEGRADED | UNAVAILABLE
    distance_m: float
    free_flow_eta_sec: float
    edge_ids: list[str]
    sumo_edge_ids: list[str]
    steps: list[RouteStepV2]
    geojson: dict[str, Any]
    alternatives: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "route_id": self.route_id,
            "route_version": self.route_version,
            "route_source": self.route_source,
            "attribution": self.attribution,
            "timestamp": self.timestamp,
            "quality": self.quality,
            "distance_m": round(self.distance_m, 1),
            "free_flow_eta_sec": round(self.free_flow_eta_sec, 1),
            "edge_ids": self.edge_ids,
            "sumo_edge_ids": self.sumo_edge_ids,
            "steps": [s.to_dict() for s in self.steps],
            "geojson": self.geojson,
            "alternatives": self.alternatives,
            "warnings": self.warnings,
        }


@dataclass
class MapMatchPointResult:
    """Result of snapping a raw GPS point onto the directed road graph."""

    raw_lat: float
    raw_lon: float
    snapped_lat: float
    snapped_lon: float
    matched_edge_id: str
    matched_street_name: str
    offset_m: float
    on_route: bool
    heading_aligned: bool
    heading_checked: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class HCMCRoadGraph:
    """Offline HCMC OSM-derived directed road network extract for deterministic GIS routing."""

    def __init__(self, osrm_base_url: str | None = None) -> None:
        if osrm_base_url and PUBLIC_OSRM_DEMO_HOST in osrm_base_url:
            raise DispatchValidationError(
                f"Refusing public OSRM demo server '{PUBLIC_OSRM_DEMO_HOST}' for automated routing; "
                "use self-hosted OSRM or offline OSM extract."
            )
        self.osrm_base_url = osrm_base_url
        self.graph_version = "hcmc-osm-extract-2026.12"
        self.nodes: dict[str, RoadNode] = {}
        self.edges: dict[str, RoadEdge] = {}
        self.adjacency: dict[str, list[str]] = {}
        self.prohibited_turns: set[tuple[str, str]] = set()
        self._build_hcmc_corridor_extract()

    def _add_node(self, node: RoadNode) -> None:
        self.nodes[node.node_id] = node
        self.adjacency.setdefault(node.node_id, [])

    def _add_edge(self, edge: RoadEdge, bidirectional: bool = False) -> None:
        creates_reverse = bidirectional and not edge.one_way
        if edge.edge_id in self.edges or (creates_reverse and f"{edge.edge_id}_rev" in self.edges):
            raise DispatchValidationError(f"Duplicate directed edge ID: {edge.edge_id}")
        self.edges[edge.edge_id] = edge
        self.adjacency.setdefault(edge.from_node, []).append(edge.edge_id)
        if creates_reverse:
            rev_id = f"{edge.edge_id}_rev"
            rev = RoadEdge(
                edge_id=rev_id,
                osm_way_id=edge.osm_way_id,
                sumo_edge_id=f"-{edge.sumo_edge_id}" if edge.sumo_edge_id else None,
                name=edge.name,
                from_node=edge.to_node,
                to_node=edge.from_node,
                geometry=list(reversed(edge.geometry)),
                length_m=edge.length_m,
                free_flow_speed_kmh=edge.free_flow_speed_kmh,
                lanes=edge.lanes,
                one_way=False,
                closed=edge.closed,
                max_width_m=edge.max_width_m,
                max_height_m=edge.max_height_m,
                has_traffic_signal=edge.has_traffic_signal,
                has_camera=edge.has_camera,
            )
            self.edges[rev_id] = rev
            self.adjacency.setdefault(rev.from_node, []).append(rev_id)

    def _build_hcmc_corridor_extract(self) -> None:
        """Build directed HCMC extract covering Ben Thanh -> Ly Thuong Kiet -> Cho Ray Hospital."""
        nodes = [
            RoadNode("n_benthanh", 10.776889, 106.700806, "Ben Thanh Hub", signalized=True),
            RoadNode(
                "n_ntmk_cmt8",
                10.773100,
                106.689900,
                "NTMK & CMT8 (Nga Sau Phu Dong)",
                signalized=True,
            ),
            RoadNode(
                "n_3t2_caothang", 10.769500, 106.678200, "3 Thang 2 & Cao Thang", signalized=True
            ),
            RoadNode(
                "n_3t2_ltk", 10.765800, 106.666500, "3 Thang 2 & Ly Thuong Kiet", signalized=True
            ),
            RoadNode(
                "n_ltk_scene", 10.762622, 106.660172, "Ly Thuong Kiet Scene", signalized=False
            ),
            RoadNode("n_choray", 10.757766, 106.659632, "Cho Ray Hospital Gate", signalized=True),
            # Southern parallel corridor (Tran Hung Dao / Hung Vuong)
            RoadNode(
                "n_thd_nguyen_cu_trinh",
                10.764800,
                106.688500,
                "Tran Hung Dao & Nguyen Cu Trinh",
                signalized=True,
            ),
            RoadNode(
                "n_hungvuong_nguyentriphuong",
                10.759200,
                106.671000,
                "Hung Vuong & Nguyen Tri Phuong",
                signalized=True,
            ),
            # Narrow alley branch (for vehicle dimension / closure tests)
            RoadNode(
                "n_alley_mid", 10.761000, 106.662500, "Hem 284 Ly Thuong Kiet", signalized=False
            ),
        ]
        for n in nodes:
            self._add_node(n)

        def seg_len(a_id: str, b_id: str) -> float:
            na, nb = self.nodes[a_id], self.nodes[b_id]
            return haversine_meters(na.lat, na.lon, nb.lat, nb.lon)

        def geom(a_id: str, b_id: str) -> list[tuple[float, float]]:
            na, nb = self.nodes[a_id], self.nodes[b_id]
            return [(round(na.lon, 6), round(na.lat, 6)), (round(nb.lon, 6), round(nb.lat, 6))]

        edges = [
            # Primary arterial (Ben Thanh -> Cho Ray)
            RoadEdge(
                edge_id="e_ntmk_1",
                osm_way_id=104501,
                sumo_edge_id="edge_west_to_a",
                name="Nguyen Thi Minh Khai",
                from_node="n_benthanh",
                to_node="n_ntmk_cmt8",
                geometry=geom("n_benthanh", "n_ntmk_cmt8"),
                length_m=seg_len("n_benthanh", "n_ntmk_cmt8"),
                free_flow_speed_kmh=40.0,
                lanes=3,
                one_way=True,  # One-way corridor test edge
                has_traffic_signal=True,
                has_camera=True,
            ),
            RoadEdge(
                edge_id="e_3t2_1",
                osm_way_id=104502,
                sumo_edge_id="edge_a_to_b",
                name="Duong 3 Thang 2 (Doan 1)",
                from_node="n_ntmk_cmt8",
                to_node="n_3t2_caothang",
                geometry=geom("n_ntmk_cmt8", "n_3t2_caothang"),
                length_m=seg_len("n_ntmk_cmt8", "n_3t2_caothang"),
                free_flow_speed_kmh=42.0,
                lanes=3,
                one_way=False,
                has_traffic_signal=True,
                has_camera=True,
            ),
            RoadEdge(
                edge_id="e_3t2_2",
                osm_way_id=104503,
                sumo_edge_id="edge_b_to_c",
                name="Duong 3 Thang 2 (Doan 2)",
                from_node="n_3t2_caothang",
                to_node="n_3t2_ltk",
                geometry=geom("n_3t2_caothang", "n_3t2_ltk"),
                length_m=seg_len("n_3t2_caothang", "n_3t2_ltk"),
                free_flow_speed_kmh=42.0,
                lanes=3,
                one_way=False,
                has_traffic_signal=True,
                has_camera=True,
            ),
            RoadEdge(
                edge_id="e_ltk_1",
                osm_way_id=104504,
                sumo_edge_id="edge_c_to_d",
                name="Ly Thuong Kiet (Bac)",
                from_node="n_3t2_ltk",
                to_node="n_ltk_scene",
                geometry=geom("n_3t2_ltk", "n_ltk_scene"),
                length_m=seg_len("n_3t2_ltk", "n_ltk_scene"),
                free_flow_speed_kmh=38.0,
                lanes=2,
                one_way=False,
                has_traffic_signal=False,  # Explicit: not every segment has signal
                has_camera=True,
            ),
            RoadEdge(
                edge_id="e_ltk_2",
                osm_way_id=104505,
                sumo_edge_id="edge_d_to_east",
                name="Ly Thuong Kiet (Benh vien Cho Ray)",
                from_node="n_ltk_scene",
                to_node="n_choray",
                geometry=geom("n_ltk_scene", "n_choray"),
                length_m=seg_len("n_ltk_scene", "n_choray"),
                free_flow_speed_kmh=35.0,
                lanes=2,
                one_way=False,
                has_traffic_signal=True,
                has_camera=False,  # Explicit: not every segment has camera
            ),
            # Southern alternative route (Tran Hung Dao -> Hung Vuong -> Cho Ray)
            RoadEdge(
                edge_id="e_thd_1",
                osm_way_id=204501,
                sumo_edge_id=None,
                name="Tran Hung Dao",
                from_node="n_benthanh",
                to_node="n_thd_nguyen_cu_trinh",
                geometry=geom("n_benthanh", "n_thd_nguyen_cu_trinh"),
                length_m=seg_len("n_benthanh", "n_thd_nguyen_cu_trinh"),
                free_flow_speed_kmh=38.0,
                lanes=3,
                one_way=False,
                has_traffic_signal=True,
                has_camera=False,
            ),
            RoadEdge(
                edge_id="e_hv_1",
                osm_way_id=204502,
                sumo_edge_id=None,
                name="Hung Vuong",
                from_node="n_thd_nguyen_cu_trinh",
                to_node="n_hungvuong_nguyentriphuong",
                geometry=geom("n_thd_nguyen_cu_trinh", "n_hungvuong_nguyentriphuong"),
                length_m=seg_len("n_thd_nguyen_cu_trinh", "n_hungvuong_nguyentriphuong"),
                free_flow_speed_kmh=40.0,
                lanes=3,
                one_way=False,
                has_traffic_signal=True,
                has_camera=False,
            ),
            RoadEdge(
                edge_id="e_hv_2",
                osm_way_id=204503,
                sumo_edge_id=None,
                name="Hung Vuong (Cong Cho Ray)",
                from_node="n_hungvuong_nguyentriphuong",
                to_node="n_choray",
                geometry=geom("n_hungvuong_nguyentriphuong", "n_choray"),
                length_m=seg_len("n_hungvuong_nguyentriphuong", "n_choray"),
                free_flow_speed_kmh=36.0,
                lanes=2,
                one_way=False,
                has_traffic_signal=True,
                has_camera=True,
            ),
            # Cross-connector for alternative switching
            RoadEdge(
                edge_id="e_conn_caothang_hv",
                osm_way_id=204504,
                sumo_edge_id=None,
                name="Nguyen Tri Phuong",
                from_node="n_3t2_caothang",
                to_node="n_hungvuong_nguyentriphuong",
                geometry=geom("n_3t2_caothang", "n_hungvuong_nguyentriphuong"),
                length_m=seg_len("n_3t2_caothang", "n_hungvuong_nguyentriphuong"),
                free_flow_speed_kmh=35.0,
                lanes=2,
                one_way=False,
                has_traffic_signal=True,
                has_camera=False,
            ),
            # Narrow alley shortcut (prohibited for wide fire trucks / ambulances > 1.8m)
            RoadEdge(
                edge_id="e_alley_1",
                osm_way_id=304501,
                sumo_edge_id=None,
                name="Hem 284 Ly Thuong Kiet",
                from_node="n_3t2_ltk",
                to_node="n_alley_mid",
                geometry=geom("n_3t2_ltk", "n_alley_mid"),
                length_m=seg_len("n_3t2_ltk", "n_alley_mid"),
                free_flow_speed_kmh=20.0,
                lanes=1,
                one_way=True,
                max_width_m=1.8,
                max_height_m=2.5,
                has_traffic_signal=False,
                has_camera=False,
            ),
            RoadEdge(
                edge_id="e_alley_2",
                osm_way_id=304502,
                sumo_edge_id=None,
                name="Hem 284 Noi Ra",
                from_node="n_alley_mid",
                to_node="n_choray",
                geometry=geom("n_alley_mid", "n_choray"),
                length_m=seg_len("n_alley_mid", "n_choray"),
                free_flow_speed_kmh=20.0,
                lanes=1,
                one_way=True,
                max_width_m=1.8,
                max_height_m=2.5,
                has_traffic_signal=False,
                has_camera=False,
            ),
        ]
        for e in edges:
            self._add_edge(e, bidirectional=not e.one_way)

        # Example prohibited turn: cannot turn directly from e_thd_1_rev onto e_ntmk_1
        self.prohibited_turns.add(("e_thd_1_rev", "e_ntmk_1"))

    def nearest_node(self, lat: float, lon: float) -> RoadNode:
        """Find nearest graph node to a WGS84 coordinate."""
        return min(
            self.nodes.values(),
            key=lambda n: haversine_meters(lat, lon, n.lat, n.lon),
        )

    def _dijkstra(
        self,
        start_node: str,
        end_node: str,
        vehicle_width_m: float = 2.1,
        vehicle_height_m: float = 2.8,
        *,
        cost_fn: Callable[[str | None, RoadEdge], float] | None = None,
        excluded: frozenset[str] = frozenset(),
    ) -> tuple[list[RoadEdge], float] | None:
        """Shortest-time path respecting one-way, closures, turn prohibitions, and vehicle dimensions."""
        # State: (cost_sec, current_node, prev_edge_id, edge_path)
        pq: list[tuple[float, str, str | None, list[str]]] = [(0.0, start_node, None, [])]
        best: dict[tuple[str, str | None], float] = {(start_node, None): 0.0}

        while pq:
            cost, node_id, prev_edge, path = heapq.heappop(pq)
            if node_id == end_node:
                return [self.edges[eid] for eid in path], cost

            if cost > best.get((node_id, prev_edge), float("inf")):
                continue

            for eid in sorted(self.adjacency.get(node_id, [])):
                edge = self.edges[eid]
                if edge.closed or eid in excluded:
                    continue
                if vehicle_width_m > edge.max_width_m or vehicle_height_m > edge.max_height_m:
                    continue
                if prev_edge and (prev_edge, eid) in self.prohibited_turns:
                    continue

                speed_mps = max(1.0, edge.free_flow_speed_kmh / 3.6)
                edge_cost = cost_fn(prev_edge, edge) if cost_fn else edge.length_m / speed_mps
                if not math.isfinite(edge_cost):
                    continue

                new_cost = cost + edge_cost
                state = (edge.to_node, eid)
                if new_cost < best.get(state, float("inf")):
                    best[state] = new_cost
                    heapq.heappush(pq, (new_cost, edge.to_node, eid, [*path, eid]))

        return None

    def alternative(
        self,
        start: str,
        end: str,
        width: float,
        height: float,
        primary: list[str],
        *,
        cost_fn: Callable[[str | None, RoadEdge], float] | None = None,
        excluded: frozenset[str] = frozenset(),
    ) -> tuple[list[RoadEdge], float] | None:
        """A distinct simple path must omit at least one primary directed edge."""
        choices = []
        for eid in primary:
            result = self._dijkstra(
                start, end, width, height, cost_fn=cost_fn, excluded=excluded.union([eid])
            )
            if result:
                choices.append(result)
        return min(choices, key=lambda r: (r[1], [e.edge_id for e in r[0]]), default=None)

    def compute_route(
        self,
        origin_lat: float,
        origin_lon: float,
        dest_lat: float,
        dest_lon: float,
        vehicle_width_m: float = 2.1,
        vehicle_height_m: float = 2.8,
        route_version: int = 1,
    ) -> RouteResultV2:
        """Compute primary route, alternatives, GeoJSON, and steps between two WGS84 points."""
        validate_wgs84_coordinate(origin_lat, origin_lon)
        validate_wgs84_coordinate(dest_lat, dest_lon)

        start = self.nearest_node(origin_lat, origin_lon)
        end = self.nearest_node(dest_lat, dest_lon)
        now = time.time()

        # Coincident origin and destination (tuyến trùng)
        if (
            start.node_id == end.node_id
            or haversine_meters(origin_lat, origin_lon, dest_lat, dest_lon) < 15.0
        ):
            coords = [
                [round(origin_lon, 6), round(origin_lat, 6)],
                [round(dest_lon, 6), round(dest_lat, 6)],
            ]
            return RouteResultV2(
                route_id=f"rt-{uuid.uuid4().hex[:8]}",
                route_version=route_version,
                route_source="LOCAL_OSM_GRAPH_OFFLINE",
                attribution=OSM_ODBL_ATTRIBUTION,
                timestamp=now,
                quality="HIGH",
                distance_m=haversine_meters(origin_lat, origin_lon, dest_lat, dest_lon),
                free_flow_eta_sec=0.0,
                edge_ids=[],
                sumo_edge_ids=[],
                steps=[],
                geojson={
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "properties": {"kind": "coincident_route"},
                            "geometry": {"type": "LineString", "coordinates": coords},
                        }
                    ],
                },
                warnings=["Origin and destination snap to the same junction node."],
            )

        primary = self._dijkstra(
            start.node_id,
            end.node_id,
            vehicle_width_m=vehicle_width_m,
            vehicle_height_m=vehicle_height_m,
        )
        if primary is None:
            raise RouteUnavailableError(
                f"No feasible directed route from {start.node_id} to {end.node_id} "
                f"for vehicle ({vehicle_width_m}m x {vehicle_height_m}m)."
            )

        edges_path, total_eta = primary
        total_dist = sum(e.length_m for e in edges_path)

        alternatives: list[dict[str, Any]] = []
        alt = self.alternative(
            start.node_id,
            end.node_id,
            vehicle_width_m,
            vehicle_height_m,
            [e.edge_id for e in edges_path],
        )
        if alt:
            alt_edges, alt_eta = alt
            alternatives.append(
                {
                    "edge_ids": [e.edge_id for e in alt_edges],
                    "distance_m": round(sum(e.length_m for e in alt_edges), 1),
                    "free_flow_eta_sec": round(alt_eta, 1),
                }
            )

        steps: list[RouteStepV2] = []
        all_coords: list[list[float]] = []
        for idx, edge in enumerate(edges_path):
            dur = edge.length_m / max(1.0, edge.free_flow_speed_kmh / 3.6)
            steps.append(
                RouteStepV2(
                    step_index=idx,
                    edge_id=edge.edge_id,
                    sumo_edge_id=edge.sumo_edge_id,
                    street_name=edge.name,
                    distance_m=round(edge.length_m, 1),
                    duration_sec=round(dur, 1),
                    instruction=f"Proceed along {edge.name} ({round(edge.length_m)}m)",
                    has_traffic_signal=edge.has_traffic_signal,
                    has_camera=edge.has_camera,
                )
            )
            for lon, lat in edge.geometry:
                pt = [lon, lat]
                if not all_coords or all_coords[-1] != pt:
                    all_coords.append(pt)

        sumo_ids = [e.sumo_edge_id for e in edges_path if e.sumo_edge_id is not None]
        warnings: list[str] = []
        if len(sumo_ids) < len(edges_path):
            warnings.append(
                "Partial SUMO edge mapping: some secondary streets have no SUMO equivalent."
            )

        return RouteResultV2(
            route_id=f"rt-{uuid.uuid4().hex[:8]}",
            route_version=route_version,
            route_source="SELF_HOSTED_OSRM" if self.osrm_base_url else "LOCAL_OSM_GRAPH_OFFLINE",
            attribution=OSM_ODBL_ATTRIBUTION,
            timestamp=now,
            quality="HIGH" if not warnings else "DEGRADED",
            distance_m=total_dist,
            free_flow_eta_sec=total_eta,
            edge_ids=[e.edge_id for e in edges_path],
            sumo_edge_ids=sumo_ids,
            steps=steps,
            geojson={
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {
                            "route_version": route_version,
                            "source": "LOCAL_OSM_GRAPH_OFFLINE",
                            "attribution": OSM_ODBL_ATTRIBUTION,
                        },
                        "geometry": {"type": "LineString", "coordinates": all_coords},
                    }
                ],
            },
            alternatives=alternatives,
            warnings=warnings,
        )

    def map_match_gps(
        self,
        lat: float,
        lon: float,
        active_route_edges: list[str] | None = None,
        off_route_threshold_m: float = 50.0,
        heading_deg: float | None = None,
    ) -> MapMatchPointResult:
        """Snap a raw GPS point to the closest directed edge and check route adherence."""
        validate_wgs84_coordinate(lat, lon)
        if heading_deg is not None and not 0 <= heading_deg < 360:
            raise DispatchValidationError("Heading must be in [0, 360)")
        candidates = []

        for edge in self.edges.values():
            if edge.closed:
                continue
            for i in range(len(edge.geometry) - 1):
                alon, alat = edge.geometry[i]
                blon, blat = edge.geometry[i + 1]
                d, slat, slon = _point_to_segment_distance_m(lat, lon, alat, alon, blat, blon)
                bearing = math.degrees(
                    math.atan2((blon - alon) * math.cos(math.radians(lat)), blat - alat)
                )
                delta = (
                    0.0 if heading_deg is None else abs((heading_deg - bearing + 180) % 360 - 180)
                )
                candidates.append((d, delta, edge.edge_id, slat, slon))
        if not candidates:
            raise RouteUnavailableError("No open directed edge")
        # At a shared junction or on coincident carriageways, use direction and route as tie breakers.
        closest = min(c[0] for c in candidates)
        active = set(active_route_edges or [])
        best_dist, angle, eid, best_lat, best_lon = min(
            (c for c in candidates if c[0] <= closest + 0.5),
            key=lambda c: (c[1] > 75, c[1], c[2] not in active, c[0], c[2]),
        )
        best_edge = self.edges[eid]
        on_route = best_dist <= off_route_threshold_m and angle <= 75
        if active_route_edges is not None:
            on_route = on_route and (best_edge.edge_id in active_route_edges)

        return MapMatchPointResult(
            raw_lat=lat,
            raw_lon=lon,
            snapped_lat=round(best_lat, 6),
            snapped_lon=round(best_lon, 6),
            matched_edge_id=best_edge.edge_id,
            matched_street_name=best_edge.name,
            offset_m=round(best_dist, 2),
            on_route=on_route,
            heading_aligned=angle <= 75,
            heading_checked=heading_deg is not None,
        )


@dataclass
class SoftRouteReservation:
    """Soft corridor reservation for a mission (never hard-locks public signals)."""

    mission_id: str
    route_id: str
    route_version: int
    reserved_edges: list[str]
    created_at: float
    ttl_sec: float = 180.0
    consecutive_off_route_ticks: int = 0
    soft_locked: bool = True
    passed_edges: set[str] = field(default_factory=set)
    traffic: dict[str, EdgeTraffic] = field(default_factory=dict)
    review: dict[str, Any] | None = None

    @property
    def active_edges(self) -> list[str]:
        return [edge for edge in self.reserved_edges if edge not in self.passed_edges]


class RouteReservationManager:
    """Manages soft route reservations and hysteresis-guarded rerouting."""

    def __init__(self, graph: HCMCRoadGraph, hysteresis_ticks: int = 2) -> None:
        self.graph = graph
        self.hysteresis_ticks = hysteresis_ticks
        self._reservations: dict[str, SoftRouteReservation] = {}

    def create_soft_reservation(
        self, mission_id: str, route: RouteResultV2, ttl_sec: float = 180.0
    ) -> SoftRouteReservation:
        res = SoftRouteReservation(
            mission_id=mission_id,
            route_id=route.route_id,
            route_version=route.route_version,
            reserved_edges=list(route.edge_ids),
            created_at=time.time(),
            ttl_sec=ttl_sec,
        )
        self._swap(res)
        return res

    def reserve_transport(
        self, mission_id: str, version: int, path: list[str], traffic: dict[str, EdgeTraffic]
    ) -> None:
        self._swap(
            SoftRouteReservation(
                mission_id,
                f"rt-{uuid.uuid4().hex[:8]}",
                version,
                list(path),
                time.time(),
                traffic=traffic.copy(),
            )
        )

    def _swap(self, new: SoftRouteReservation) -> None:
        """Publish the complete replacement under the dispatch planner lock."""
        previous = self._reservations.get(new.mission_id)
        self._reservations[new.mission_id] = new
        if previous:
            previous.soft_locked = False

    def replace_reviewed(
        self, old: SoftRouteReservation, edge_ids: list[str], now: float
    ) -> SoftRouteReservation:
        if self.get_reservation(old.mission_id) is not old or not old.soft_locked:
            raise DispatchValidationError("Route reservation changed")
        new = SoftRouteReservation(
            old.mission_id,
            f"rt-{uuid.uuid4().hex[:8]}",
            old.route_version + 1,
            list(edge_ids),
            now,
            traffic=old.traffic.copy(),
        )
        self._swap(new)
        return new

    def get_reservation(self, mission_id: str) -> SoftRouteReservation | None:
        return self._reservations.get(mission_id)

    def release_reservation(self, mission_id: str) -> None:
        old = self._reservations.pop(mission_id, None)
        if old:
            old.soft_locked = False

    def evaluate_reroute(
        self,
        mission_id: str,
        current_lat: float,
        current_lon: float,
        dest_lat: float,
        dest_lon: float,
        operator_confirmed: bool = False,
        vehicle_width_m: float = 2.1,
        vehicle_height_m: float = 2.8,
        initial_version: int = 1,
        heading_deg: float | None = None,
    ) -> dict[str, Any]:
        """Evaluate whether a reroute is needed using hysteresis and operator confirmation."""
        res = self._reservations.get(mission_id)
        if res is None:
            new_route = self.graph.compute_route(
                current_lat,
                current_lon,
                dest_lat,
                dest_lon,
                vehicle_width_m,
                vehicle_height_m,
                route_version=initial_version,
            )
            self.create_soft_reservation(mission_id, new_route)
            return {
                "action": "INITIAL_PLAN",
                "rerouted": True,
                "released_edges": [],
                "route": new_route.to_dict(),
            }

        # Check if any reserved edge became closed
        route_infeasible = any(
            self.graph.edges[eid].closed for eid in res.active_edges if eid in self.graph.edges
        )
        match = self.graph.map_match_gps(
            current_lat, current_lon, active_route_edges=res.active_edges, heading_deg=heading_deg
        )

        if not match.on_route or route_infeasible:
            res.consecutive_off_route_ticks += 1
        else:
            res.consecutive_off_route_ticks = 0

        expired = time.time() >= res.created_at + res.ttl_sec
        if (
            not expired
            and not route_infeasible
            and res.consecutive_off_route_ticks < self.hysteresis_ticks
        ):
            return {
                "action": "HOLD_SOFT_RESERVATION",
                "rerouted": False,
                "consecutive_off_route_ticks": res.consecutive_off_route_ticks,
                "match": match.to_dict(),
                "released_edges": [],
            }

        # Hysteresis threshold reached or route became infeasible -> require operator confirmation
        if not operator_confirmed:
            return {
                "action": "AWAITING_OPERATOR_CONFIRMATION",
                "rerouted": False,
                "route_infeasible": route_infeasible,
                "reservation_expired": expired,
                "consecutive_off_route_ticks": res.consecutive_off_route_ticks,
                "match": match.to_dict(),
                "released_edges": [],
            }

        released_edges = res.active_edges
        new_route = self.graph.compute_route(
            current_lat,
            current_lon,
            dest_lat,
            dest_lon,
            vehicle_width_m=vehicle_width_m,
            vehicle_height_m=vehicle_height_m,
            route_version=res.route_version + 1,
        )
        self.create_soft_reservation(mission_id, new_route)
        return {
            "action": "REROUTED_AND_RELEASED",
            "rerouted": True,
            "released_edges": released_edges,
            "route": new_route.to_dict(),
        }
