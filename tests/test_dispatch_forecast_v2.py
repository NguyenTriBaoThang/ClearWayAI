"""T71 dispatch forecasts, frozen model routing and measured clearance bounds."""

import hashlib
import json
import sys
from datetime import datetime, timezone

if sys.version_info >= (3, 11):
    from datetime import UTC
else:
    UTC = timezone.utc

import pytest

from ai.clearance import dispatch_prediction as dp
from ai.clearance.calibrate_dispatch import LABELS, calibrate
from controller.mission.dispatch_forecast import ForecastRequest, forecast
from controller.mission.dispatch_mission import (
    DispatchConflictError,
    DispatchMissionManagerV2,
    DispatchMissionStatus,
    GeoCoordinate,
)
from controller.routing.gis_router import HCMCRoadGraph, SoftRouteReservation

ORIGIN = GeoCoordinate(10.776889, 106.700806)
TARGET = GeoCoordinate(10.757766, 106.659632)
EDGE = "e_ntmk_1"


@pytest.fixture
def trip():
    manager = DispatchMissionManagerV2()
    mission, _ = manager.create_mission("AMB-339", ORIGIN, TARGET)
    return manager, mission, HCMCRoadGraph()


def request(now, *, queue=10, **overrides):
    body = {
        "route_version": 1,
        "source": "SUMO",
        "transition_s": 6,
        "buffer_s": 3,
        "edges": {
            EDGE: {"plan_id": dp.PLAN, "history": [{"timestamp": now, "queue_length_m": queue}]}
        },
    }
    return ForecastRequest.model_validate(body | overrides)


def test_fixed_eta_longer_queue_advances_deadline(trip):
    _, mission, graph = trip
    now = mission.created_at
    light, heavy = [forecast(mission, graph, None, request(now, queue=q), now) for q in (10, 25)]
    a, b = light["edges"][0], heavy["edges"][0]
    assert a["sumo_signal_id"] == "node_a"
    assert a["eta_s"] == b["eta_s"]
    assert a["trigger_in_s"] - b["trigger_in_s"] == pytest.approx(6)
    assert b["trigger_in_s"] == pytest.approx(b["eta_lower_s"] - b["clearance"]["upper_s"] - 6 - 3)
    assert b["deadline_at"] == pytest.approx(now + b["trigger_in_s"], abs=1e-5, rel=0)
    assert heavy["real_actuator_permitted"] is False
    assert all(row["eta_lower_s"] <= row["eta_s"] <= row["eta_upper_s"] for row in heavy["edges"])
    assert all(
        x["eta_s"] == y["eta_entry_s"]
        for x, y in zip(heavy["edges"], heavy["edges"][1:], strict=False)
    )


def test_travel_time_uncertainty_expiry_and_progress(trip):
    manager, mission, graph = trip
    now = mission.created_at

    def row(spread, stamp):
        req = request(
            now,
            edges={
                EDGE: {
                    "travel_time": {"seconds": 30, "observed_at": stamp, "uncertainty_s": spread}
                }
            },
        )
        return forecast(mission, graph, None, req, now)["edges"][0]

    narrow, wide = row(2, now), row(9, now)
    assert narrow["eta_s"] == wide["eta_s"] == pytest.approx(30, abs=0.1)
    assert wide["eta_lower_s"] < narrow["eta_lower_s"] < narrow["eta_upper_s"] < wide["eta_upper_s"]
    assert row(1, now - 31)["eta_basis"] == "GRAPH_FREE_FLOW_STALE_TRAVEL_TIME"
    edge = graph.edges[EDGE]
    (ax, ay), (bx, by) = edge.geometry[0], edge.geometry[-1]
    manager.update_gps(
        mission.mission_id, (ay + by) / 2, (ax + bx) / 2, speed_kmh=10, observed_at=now
    )
    middle = row(2, now)
    assert middle["eta_basis"] == "EDGE_TRAVEL_TIME+GPS_SPEED"
    manager.update_gps(mission.mission_id, by, bx, observed_at=now)
    assert row(2, now)["status"] == "PASSED"


def test_near_stopped_probe_keeps_signed_deadline(trip):
    manager, mission, graph = trip
    now = mission.created_at
    edge = graph.edges[EDGE]
    (ax, ay), (bx, by) = edge.geometry[0], edge.geometry[-1]
    frac = 1 - 15 / edge.length_m
    manager.update_gps(
        mission.mission_id, ay + frac * (by - ay), ax + frac * (bx - ax), observed_at=now
    )
    row = forecast(mission, graph, None, request(now), now)["edges"][0]
    assert row["eta_startup_margin_s"] == pytest.approx(
        dp.calibration()["eta_probe"]["startup_margin_s"]
    )
    assert row["trigger_in_s"] < 0 and row["deadline_at"] < now


def test_gps_age_offroute_and_version_gate(trip):
    manager, mission, graph = trip
    now = mission.created_at
    manager.update_gps(mission.mission_id, ORIGIN.lat, ORIGIN.lon, observed_at=now - 17)
    stale = forecast(mission, graph, None, request(now), now)
    assert stale["status"] == "GPS_STALE_OR_MISSING"
    assert all(r["eta_s"] is r["trigger_in_s"] is None for r in stale["edges"])
    with pytest.raises(DispatchConflictError):
        manager.update_gps(mission.mission_id, ORIGIN.lat, ORIGIN.lon, observed_at=now - 18)
    manager.update_gps(mission.mission_id, 10.8, 106.7, observed_at=now)
    assert forecast(mission, graph, None, request(now), now)["status"] == "GPS_MATCH_UNCERTAIN"
    with pytest.raises(DispatchConflictError):
        forecast(mission, graph, None, request(now, route_version=2), now)
    with pytest.raises(DispatchConflictError):
        forecast(mission, graph, None, request(now, edges={"not-on-route": {}}), now)


def test_confirmed_reservation_version_and_expiry(trip):
    _, mission, graph = trip
    now = mission.created_at
    route = graph.compute_route(ORIGIN.lat, ORIGIN.lon, TARGET.lat, TARGET.lon)
    res = SoftRouteReservation(
        mission.mission_id, route.route_id, 2, route.edge_ids, now, ttl_sec=5
    )
    with pytest.raises(DispatchConflictError):
        forecast(mission, graph, res, request(now), now)
    assert (
        forecast(mission, graph, res, request(now, route_version=2), now)["route_id"]
        == route.route_id
    )
    with pytest.raises(DispatchConflictError, match="expired"):
        forecast(mission, graph, res, request(now, route_version=2), now + 6)


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"timestamp": 88}, "STALE_TRAFFIC"),
        ({"queue_length_m": None}, "QUEUE_UNKNOWN"),
        ({"weather": "rain"}, "DOMAIN_SHIFT"),
        ({"queue_length_m": 180}, "DOMAIN_SHIFT"),
    ],
)
def test_insufficient_clearance_evidence(changes, reason):
    sample = dp.TrafficSample.model_validate({"timestamp": 100, "queue_length_m": 10} | changes)
    result = dp.clearance([sample], "SUMO", "edge_west_to_a", dp.PLAN, 100)
    assert result["reason"] == reason
    assert result["point_s"] is result["upper_s"] is None


def test_models_use_real_history_schema_and_pins(monkeypatch):
    episode = json.loads(LABELS.read_bytes())["episodes"][24]
    samples = [dp.TrafficSample(timestamp=96 + i, **r) for i, r in enumerate(episode["history"])]

    def predict(rows):
        return dp.clearance(rows, "SUMO", "edge_west_to_a", dp.PLAN, 100)

    assert predict(samples)["model"] == dp.SEQUENCE
    assert predict(samples[-1:])["model"] == dp.TABULAR
    samples[0].timestamp -= 1
    assert predict(samples)["model"] == dp.TABULAR
    cal = dp.calibration()
    monkeypatch.setattr(
        dp,
        "calibration",
        lambda: cal | {"model_sha256": cal["model_sha256"] | {dp.TABULAR: "invalid"}},
    )
    fallback = predict(samples[-1:])
    assert fallback["model"] == dp.QUEUE and fallback["reason"] == "MODEL_OR_SCHEMA_MISMATCH"
    monkeypatch.setattr(dp, "calibration", lambda: cal | {"feature_schema": []})
    assert predict(samples)["upper_s"] is None


def test_catalog_speed_only_when_fresh_and_matched(trip):
    _, mission, graph = trip
    # datetime capture clocks round this Unix float up to the next microsecond.
    now = int(mission.created_at) + 1.00000075
    req = request(now, edges={EDGE: {"camera_id": "camera", "plan_id": dp.PLAN}})
    traffic = {
        "quality": "USABLE",
        "captured_at": datetime.fromtimestamp(now, UTC),
        "edge_id": EDGE,
    }
    metrics = {"freshness": "FRESH", "speed_kmh": 10, "queue_length_m": 20}

    def run():
        return forecast(
            mission,
            graph,
            None,
            req,
            now,
            lambda _: {"traffic_observation": traffic, "congestion": metrics},
        )["edges"][0]

    assert run()["eta_basis"] == "T69_CALIBRATED_SPEED"
    assert run()["trigger_in_s"] is None
    metrics["speed_kmh"] = 0
    assert run()["status"] == "STATIONARY_TRAFFIC_TRAVEL_TIME_UNKNOWN"
    assert run()["eta_s"] is None
    for freshness in ("STALE", "REPLAY_TIME"):
        metrics["freshness"] = freshness
        assert run()["eta_basis"] == "GRAPH_FREE_FLOW"
    metrics["freshness"] = "FRESH"
    traffic["edge_id"] = "other"
    assert run()["clearance"]["reason"] == "CAMERA_UNAVAILABLE_OR_STALE"


def test_frozen_evaluation_reproduces_artifact():
    score = calibrate(LABELS)
    frozen = dp.calibration()
    assert (
        hashlib.sha256(LABELS.read_text(encoding="utf-8").encode()).hexdigest()
        == frozen["labels_sha256"]
    )
    for name in (dp.TABULAR, dp.SEQUENCE, dp.QUEUE):
        assert score["models"][name] == pytest.approx(frozen["models"][name], abs=1e-5)
        assert score["models"][name]["n_calibration"] == 24
        assert score["models"][name]["n_test"] == 16
    assert score["eta_probe"] == pytest.approx(frozen["eta_probe"])


def test_second_leg_discards_first_leg_reservation(trip):
    manager, mission, graph = trip
    first = graph.compute_route(ORIGIN.lat, ORIGIN.lon, TARGET.lat, TARGET.lon)
    prior = SoftRouteReservation(
        mission.mission_id, first.route_id, 3, first.edge_ids, mission.created_at
    )
    for status in ("PLANNED", "PREPARING", "READY", "PASSING", "ON_SCENE"):
        if status == "ON_SCENE":
            manager.update_gps(mission.mission_id, TARGET.lat, TARGET.lon)
        manager.transition_status(mission.mission_id, DispatchMissionStatus(status))
    manager.confirm_patient_pickup(
        mission.mission_id, "operator", GeoCoordinate(10.762622, 106.660172)
    )
    manager.update_gps(mission.mission_id, TARGET.lat, TARGET.lon)
    result = forecast(
        mission,
        graph,
        prior,
        request(mission.updated_at, edges={}, route_version=2),
        mission.updated_at,
    )
    assert result["leg"] == "SCENE_TO_HOSPITAL" and result["route_version"] == 2
    assert result["edges"] and result["route_id"] != prior.route_id


def test_http_forecast_and_phase_gates(operator_client):
    with operator_client() as client:
        base = "/api/v2/dispatch/missions"
        mission = client.post(
            base, json={"origin": ORIGIN.to_dict(), "scene": TARGET.to_dict()}
        ).json()
        url = f"{base}/{mission['mission_id']}"
        body = request(mission["created_at"]).model_dump()
        response = client.post(url + "/forecast", json=body)
        assert response.status_code == 200
        rows = response.json()["edges"]
        assert rows[0]["clearance"]["model"] == dp.QUEUE
        other = rows[1]["edge_id"]
        body["edges"][other] = body["edges"][EDGE]
        wrong = client.post(url + "/forecast", json=body).json()["edges"][1]
        assert wrong["clearance"]["reason"] == "UNCONFIRMED_PHASE_MOVEMENT"
        assert wrong["deadline_at"] is None
        assert client.post(url + "/forecast", json=body | {"route_version": 2}).status_code == 409
        assert client.post(url + "/forecast", json=body | {"transition_s": -1}).status_code == 422
        client.post(url + "/cancel", json={}).raise_for_status()
        assert client.post(url + "/forecast", json=body).status_code == 409
