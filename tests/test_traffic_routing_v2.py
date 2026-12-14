"""T93 deterministic routing replay, matching, forecast and ETA holdout."""

import json
import math
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from ai.clearance.traffic_eta import MODEL, REPLAY, replay, train
from apps.api.src.main import app
from controller.mission.dispatch_forecast import ForecastRequest, forecast
from controller.mission.dispatch_mission import DispatchMissionManagerV2, GeoCoordinate
from controller.routing.gis_router import HCMCRoadGraph, RouteUnavailableError
from controller.routing.traffic_route import EdgeTraffic, compare, edge_eta

START, END, FIRST = "n_benthanh", "n_ltk_scene", "e_ntmk_1"


def test_route_fixture_and_api():
    fixture = json.loads(REPLAY.read_text())
    assert replay() == fixture
    client = TestClient(app)
    url = "/api/v2/routing/compare"
    response = client.post(url, json=fixture["input"])
    assert response.status_code == 200
    result = response.json()
    for name, expected in fixture["routes"].items():
        assert result[name]["edge_ids"] == expected["edge_ids"]
        for key, value in expected.items():
            if key != "edge_ids":
                assert result[name][key] == pytest.approx(value, abs=1e-6)
    fast = result["traffic_aware"]
    assert fast["edge_ids"][0] == "e_thd_1"
    assert fast["cost_s"] < result["free_flow"]["cost_s"]
    assert fast["edge_ids"] != result["alternative"]["edge_ids"]
    assert any(row["turn_s"] > 0 for row in fast["steps"])
    assert result["shortest"]["steps"][0]["storage_penalty_s"] == pytest.approx(24.3)
    assert client.post(url, json=fixture["input"] | {"start": "missing"}).status_code == 422
    assert client.post(url, json=fixture["input"] | {"vehicle_width_m": 10}).status_code == 404


def test_travel_sources_and_bounds():
    edge = HCMCRoadGraph().edges[FIRST]
    s = EdgeTraffic(
        observed_at=60,
        aggregate_usable=True,
        aggregate_s=173,
        aggregate_samples=3,
        simulated_kmh=12,
        uncertainty_s=9,
    )
    row = edge_eta(edge, s, 60)
    assert row["observed_aggregate_s"] == row["eta_s"] == 173
    assert row["simulated_s"] > row["free_flow_s"]
    assert (row["lower_s"], row["upper_s"]) == (164, 182)
    for update in [{"aggregate_samples": 2}, {"aggregate_usable": False}]:
        sim = edge_eta(edge, s.model_copy(update=update), 60)
        assert sim["eta_s"] == sim["simulated_s"] and sim["observed_aggregate_s"] is None
    for sample, now in [(s, 59), (s, 91), (None, 60)]:
        fallback = edge_eta(edge, sample, now)
        assert fallback["simulated_s"] is None and fallback["observed_aggregate_s"] is None
        assert 0 < fallback["lower_s"] < fallback["free_flow_s"] < fallback["upper_s"] < math.inf


@pytest.mark.parametrize("condition", [{"closed": True}, {"simulated_kmh": 0}, {"storage_free": 0}])
def test_inaccessible_links_and_scene(condition):
    graph = HCMCRoadGraph()
    changes = {FIRST: EdgeTraffic(observed_at=60, **condition)}
    assert FIRST not in compare(graph, START, END, changes, 60)["traffic_aware"]["edge_ids"]
    assert not graph.edges[FIRST].closed
    denied = {
        k: EdgeTraffic(observed_at=1, scene_access=False)
        for k, e in graph.edges.items()
        if e.to_node == END
    }
    with pytest.raises(RouteUnavailableError):
        compare(graph, START, END, denied, 60)
    with pytest.raises(RouteUnavailableError):
        compare(graph, START, END, {}, 60, height=10)


def test_parallel_link_ids_and_access_delay():
    graph = HCMCRoadGraph()
    edge = graph.edges[FIRST]
    graph._add_edge(replace(edge, edge_id="express", free_flow_speed_kmh=70, max_width_m=2.3))
    result = compare(
        graph, START, edge.to_node, {"express": EdgeTraffic(observed_at=1, access_delay_s=500)}, 1
    )
    assert result["free_flow"]["edge_ids"] == ["express"]
    assert result["traffic_aware"]["edge_ids"] == [FIRST]
    assert result["alternative"]["steps"][-1]["scene_access_s"] == 500
    assert compare(graph, START, edge.to_node, {}, 1, width=2.5)["free_flow"]["edge_ids"] == [FIRST]


def test_wrong_direction_matches_reverse_carriageway():
    graph = HCMCRoadGraph()
    edge = graph.edges["e_thd_1"]
    (x, y), (u, v) = edge.geometry
    lat, lon = (y + v) / 2, (x + u) / 2
    reverse = math.degrees(math.atan2((x - u) * math.cos(math.radians(lat)), y - v)) % 360
    match = graph.map_match_gps(lat, lon, [edge.edge_id], heading_deg=reverse)
    assert match.heading_checked and not match.on_route and match.matched_edge_id == "e_thd_1_rev"
    graph.edges["e_thd_1_rev"].closed = True
    wrong = graph.map_match_gps(lat, lon, [edge.edge_id], heading_deg=reverse)
    assert not wrong.on_route and not wrong.heading_aligned


def test_forecast_uses_components_and_drops_deadlines_on_gps_loss():
    graph = HCMCRoadGraph()
    manager = DispatchMissionManagerV2()
    a, b = graph.nodes[START], graph.nodes[END]
    m, _ = manager.create_mission(
        "AMB-339", GeoCoordinate(a.lat, a.lon), GeoCoordinate(b.lat, b.lon)
    )
    now = m.created_at
    req = ForecastRequest.model_validate(
        {
            "route_version": 1,
            "transition_s": 6,
            "buffer_s": 3,
            "edges": {FIRST: {"traffic": {"observed_at": now, "simulated_kmh": 14}}},
        }
    )
    row = forecast(m, graph, None, req, now)["edges"][0]
    assert row["eta_s"] == row["travel_components"]["simulated_s"]
    assert row["eta_lower_s"] < row["eta_s"] < row["eta_upper_s"]
    for stamp in (now + 16, now):
        if stamp == now:
            m.current_gps = None
        result = forecast(m, graph, None, req, stamp)
        assert result["status"] == "GPS_STALE_OR_MISSING"
        assert all(r["eta_s"] is None and r["deadline_at"] is None for r in result["edges"])


def test_held_out_eta_error():
    model = train()
    assert model == json.loads(MODEL.read_text())
    sim = model["simulation"]
    assert [r["seed"] for r in sim["probes"]] == list(range(125, 141))
    assert sim["ridge"]["mae_s"] == pytest.approx(
        sum(abs(r["prediction_s"] - r["actual_s"]) for r in sim["probes"]) / 16, abs=1e-6
    )
    assert sim["ridge"]["rmse_s"] < sim["free_flow"]["rmse_s"]
    assert model["real"] == {"status": "BLOCKED_EXTERNAL", "n": 0}
