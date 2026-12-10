from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from apps.api.src.main import app
from controller.mission.dispatch_mission import DispatchValidationError
from controller.routing.corridor_graph import build_corridor
from controller.routing.gis_router import HCMCRoadGraph, haversine_meters

REQUEST = {
    "origin_lat": 10.776889,
    "origin_lon": 106.700806,
    "dest_lat": 10.762622,
    "dest_lon": 106.660172,
}
SCENE = "n_ltk_scene"
ENDPOINT = "/api/v2/routing/corridor"


def layer(data, name):
    return [f for f in data["features"] if f["properties"]["layer"] == name]


def test_route_layers_and_mapping_from_api():
    res = TestClient(app).post(ENDPOINT, json={**REQUEST, "buffer_m": 100, "route_version": 3})
    assert res.status_code == 200
    data = res.json()
    assert data["type"] == "FeatureCollection"
    assert data["mode"] == "OFFLINE_FIXTURE" and data["timestamp"] > 0 and data["source"]
    assert data["route_version"] == 3 and data["alternative_paths"]
    props = {f["properties"]["edge_id"]: f["properties"] for f in layer(data, "edge")}
    assert len(props) == len(layer(data, "edge"))
    assert "feeder" in props["e_conn_caothang_hv_rev"]["roles"]
    assert "exit" in props["e_conn_caothang_hv"]["roles"]
    assert "alternative" in props["e_hv_1"]["roles"]
    assert props["e_ltk_1"]["route_order"] == [3]
    assert props["e_3t2_1"]["storage_estimate_vehicles"] > 0
    assert props["e_3t2_1"]["camera_coverage"] == "FIXTURE_COVERED"
    assert all(e["state"] == "UNKNOWN" for e in props.values())
    assert data["sumo_mapping"]["e_ltk_2_rev"] == "edge_east_to_d"
    assert data["sumo_mapping"]["e_hv_1"] is None
    assert "e_3t2_1" in props["e_ntmk_1"]["controllable_movements"]
    assert props["e_ltk_1"]["controllable_movements"] == []
    assert {"node_id": SCENE, "reason": "CROSSINGS_UNKNOWN"} in data["manual_review"]


def test_directed_buffer_clips_geometry_and_accumulates_distance():
    graph = HCMCRoadGraph()
    route = graph.compute_route(**REQUEST)
    data = build_corridor(graph, route, SCENE, 100, 2.1, 2.8)
    for f in layer(data, "approach") + layer(data, "egress"):
        (x, y), (u, v) = f["geometry"]["coordinates"]
        assert haversine_meters(y, x, v, u) == pytest.approx(100, abs=0.2)
        scene_point = (u, v) if f["properties"]["layer"] == "approach" else (x, y)
        assert scene_point == (REQUEST["dest_lon"], REQUEST["dest_lat"])
    length = graph.edges["e_ltk_1"].length_m
    larger = build_corridor(graph, route, SCENE, length + 30, 2.1, 2.8)
    lengths = {
        f["properties"]["edge_id"]: f["properties"]["length_m"] for f in layer(larger, "approach")
    }
    assert lengths["e_ltk_1"] == length
    assert lengths["e_3t2_2"] == pytest.approx(30)


def test_restricted_turn_and_no_exit():
    graph = HCMCRoadGraph()
    graph.prohibited_turns.add(("e_conn_caothang_hv_rev", "e_3t2_2"))
    graph.prohibited_turns.add(("e_ltk_1", "e_ltk_2"))
    route = graph.compute_route(**REQUEST)
    data = build_corridor(graph, route, SCENE, 250, 2.1, 2.8)
    assert ("e_conn_caothang_hv_rev", "e_3t2_2") not in {
        (m["from_edge"], m["to_edge"]) for m in data["movements"]
    }
    assert not layer(data, "egress")
    assert layer(data, "scene")[0]["properties"]["exit_status"] == "UNKNOWN"
    assert {"node_id": SCENE, "reason": "NO_FEASIBLE_EXIT"} in data["manual_review"]
    with pytest.raises(DispatchValidationError):
        build_corridor(
            graph, replace(route, edge_ids=["e_ntmk_1", "e_ltk_1"]), SCENE, 250, 2.1, 2.8
        )


def test_duplicate_edge_narrow_access_and_known_crossings():
    graph = HCMCRoadGraph()
    with pytest.raises(DispatchValidationError, match="Duplicate"):
        graph._add_edge(graph.edges["e_ltk_1"])
    crossing = (106.6602, 10.7626)
    graph.nodes[SCENE].crossings = [crossing]
    for width, height, has_alley in [(1.7, 2.4, True), (2.1, 2.4, False), (1.7, 2.8, False)]:
        route = graph.compute_route(**REQUEST, vehicle_width_m=width, vehicle_height_m=height)
        data = build_corridor(graph, route, SCENE, 2500, width, height)
        assert ("e_alley_1" in data["sumo_mapping"]) is has_alley
        assert layer(data, "crossing")[0]["geometry"]["coordinates"] == list(crossing)


def test_invalid_buffer_and_coincident_pickup():
    client = TestClient(app)
    assert client.post(ENDPOINT, json={**REQUEST, "buffer_m": 0}).status_code == 422
    data = client.post(
        ENDPOINT,
        json={**REQUEST, "origin_lat": REQUEST["dest_lat"], "origin_lon": REQUEST["dest_lon"]},
    ).json()
    assert {"node_id": SCENE, "reason": "NO_APPROACH_ROUTE"} in data["manual_review"]
