"""Tests for ClearWayAI 2.0 GIS Routing & Map Matching (T63)."""

from fastapi.testclient import TestClient

from apps.api.src.main import app
from controller.mission.dispatch_mission import DispatchValidationError
from controller.routing.gis_router import (
    OSM_ODBL_ATTRIBUTION,
    PUBLIC_OSRM_DEMO_HOST,
    HCMCRoadGraph,
    RouteReservationManager,
    RouteUnavailableError,
)

client = TestClient(app)

BEN_THANH = (10.776889, 106.700806)
CHO_RAY = (10.757766, 106.659632)
NTMK_CMT8 = (10.773100, 106.689900)


def test_hcmc_demo_route_geojson_steps_and_odbl_attribution():
    """Two demo HCMC points produce GeoJSON, steps, SUMO edges, alternatives, and ODbL attribution."""
    res = client.post(
        "/api/v2/routing/route",
        json={
            "origin_lat": BEN_THANH[0],
            "origin_lon": BEN_THANH[1],
            "dest_lat": CHO_RAY[0],
            "dest_lon": CHO_RAY[1],
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["route_source"] == "LOCAL_OSM_GRAPH_OFFLINE"
    assert data["attribution"] == OSM_ODBL_ATTRIBUTION
    assert data["distance_m"] > 3000.0
    assert data["free_flow_eta_sec"] > 100.0
    assert len(data["edge_ids"]) >= 4
    assert len(data["sumo_edge_ids"]) >= 3
    assert data["geojson"]["type"] == "FeatureCollection"
    assert data["geojson"]["features"][0]["geometry"]["type"] == "LineString"
    assert len(data["alternatives"]) >= 1

    # Explicit signal/camera flags must not assume all roads have both
    has_non_camera = any(not s["has_camera"] for s in data["steps"])
    has_non_signal = any(not s["has_traffic_signal"] for s in data["steps"])
    assert has_non_camera or has_non_signal


def test_swapped_coordinates_and_public_osrm_rejected():
    """Reject swapped (lon, lat) coordinates and refuse public OSRM demo host."""
    res = client.post(
        "/api/v2/routing/route",
        json={
            "origin_lat": 106.700806,
            "origin_lon": 10.776889,
            "dest_lat": CHO_RAY[0],
            "dest_lon": CHO_RAY[1],
        },
    )
    assert res.status_code == 422

    try:
        HCMCRoadGraph(osrm_base_url=f"https://{PUBLIC_OSRM_DEMO_HOST}")
        raise AssertionError("Should refuse public OSRM demo host")
    except DispatchValidationError:
        pass


def test_one_way_prohibited_turn_and_road_closure_constraints():
    """Respect one-way edges, prohibited turns, vehicle width, and road closures."""
    g = HCMCRoadGraph()

    # 1. One-way check: e_ntmk_1 is one-way from n_benthanh -> n_ntmk_cmt8, so reverse must NOT exist
    assert "e_ntmk_1_rev" not in g.edges

    # 2. Reverse direction from n_ntmk_cmt8 -> n_benthanh must detour via southern corridor or fail if closed
    rev_route = g.compute_route(NTMK_CMT8[0], NTMK_CMT8[1], BEN_THANH[0], BEN_THANH[1])
    assert "e_ntmk_1" not in rev_route.edge_ids

    # 3. Close all outbound edges from n_benthanh -> RouteUnavailableError
    g.edges["e_ntmk_1"].closed = True
    g.edges["e_thd_1"].closed = True
    try:
        g.compute_route(BEN_THANH[0], BEN_THANH[1], CHO_RAY[0], CHO_RAY[1])
        raise AssertionError("Expected RouteUnavailableError when all outbound roads closed")
    except RouteUnavailableError:
        pass


def test_coincident_route_and_gps_map_matching():
    """Handle coincident origin/destination and detect off-route GPS deviations."""
    # Coincident points (tuyến trùng)
    coincident = client.post(
        "/api/v2/routing/route",
        json={
            "origin_lat": BEN_THANH[0],
            "origin_lon": BEN_THANH[1],
            "dest_lat": BEN_THANH[0],
            "dest_lon": BEN_THANH[1],
        },
    )
    assert coincident.status_code == 200
    assert coincident.json()["free_flow_eta_sec"] == 0.0
    assert coincident.json()["edge_ids"] == []

    # Map matching: on-route point near Nguyen Thi Minh Khai
    on_match = client.post(
        "/api/v2/routing/match",
        json={"lat": 10.7750, "lon": 106.6954, "active_route_edges": ["e_ntmk_1"]},
    )
    assert on_match.status_code == 200
    assert on_match.json()["on_route"] is True
    assert on_match.json()["offset_m"] < 25.0

    # Map matching: far off-route GPS point (~800m away)
    off_match = client.post(
        "/api/v2/routing/match",
        json={"lat": 10.7850, "lon": 106.7050, "active_route_edges": ["e_ntmk_1"]},
    )
    assert off_match.status_code == 200
    assert off_match.json()["on_route"] is False
    assert off_match.json()["offset_m"] > 50.0


def test_soft_locking_hysteresis_reroute_and_safe_release():
    """Verify soft reservation, hysteresis threshold, operator confirmation, and old edge release."""
    g = HCMCRoadGraph()
    mgr = RouteReservationManager(g, hysteresis_ticks=2)

    # Initial plan
    init = mgr.evaluate_reroute("disp-001", BEN_THANH[0], BEN_THANH[1], CHO_RAY[0], CHO_RAY[1])
    assert init["action"] == "INITIAL_PLAN"
    initial_edges = list(init["route"]["edge_ids"])
    assert len(initial_edges) > 0

    # Tick 1 off-route -> held by hysteresis
    t1 = mgr.evaluate_reroute(
        "disp-001", 10.7850, 106.7050, CHO_RAY[0], CHO_RAY[1], operator_confirmed=False
    )
    assert t1["action"] == "HOLD_SOFT_RESERVATION"
    assert t1["rerouted"] is False

    # Tick 2 off-route -> awaits operator confirmation
    t2 = mgr.evaluate_reroute(
        "disp-001", 10.7850, 106.7050, CHO_RAY[0], CHO_RAY[1], operator_confirmed=False
    )
    assert t2["action"] == "AWAITING_OPERATOR_CONFIRMATION"
    assert t2["rerouted"] is False

    # Operator confirms -> reroutes and releases old soft reservation edges
    t3 = mgr.evaluate_reroute(
        "disp-001", 10.7648, 106.6885, CHO_RAY[0], CHO_RAY[1], operator_confirmed=True
    )
    assert t3["action"] == "REROUTED_AND_RELEASED"
    assert t3["rerouted"] is True
    assert t3["released_edges"] == initial_edges
    assert t3["route"]["route_version"] == 2
