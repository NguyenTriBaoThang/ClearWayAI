"""Lane storage, mixed traffic, partial sensors and downstream-first decisions."""

import pytest
from pydantic import ValidationError

from controller.routing.gis_router import HCMCRoadGraph
from controller.scheduler.link_storage import ExitWindow, assess_turn, fixture, route_storage

PATH = ["e_ntmk_1", "e_3t2_1", "e_3t2_2"]
NOW = 1000


def observation(index=0):
    prefix = ("edge_a_to_b", "edge_b_to_c")[index]
    lanes = {
        f"{prefix}_{i}": {
            "stock": {"car": 3, "motorcycle": 4},
            "queued": {"car": 2, "motorcycle": 3},
            "arrivals_upper": {"car": 1},
            "previous_departures": {"car": 4, "motorcycle": 1},
            "entry_free_m": 100,
        }
        for i in range(3)
    }
    return {
        "to_edge": PATH[index + 1],
        "observed_at": NOW,
        "window_s": 60,
        "coverage": "FULL",
        "exit_open": True,
        "profile": "SUMO_SPILLBACK_SINGLE_FILE_V1",
        "lanes": lanes,
        "turn_batch": {
            key: {"car": 2, "emergency_ambulance": 1} if key.endswith("_0") else {} for key in lanes
        },
    }


def evaluate(raw):
    return assess_turn(
        HCMCRoadGraph(), *PATH[:2], ExitWindow.model_validate(raw), NOW, "SUMO", None
    )


def test_conservation_and_mixed_units_use_calibrated_spacing():
    raw = observation()
    result = evaluate(raw)
    assert result["action"] == "CAN_RECEIVE"
    assert result["capacity_lane_m"] == 900 and result["stock_vehicles"] == 21
    assert result["estimated_departures_vehicles"] == 9
    assert result["stock_forecast_vehicles"] == 21 + 3 - 9
    assert result["queue_forecast_vehicles"] == 15 + 3 - 9
    assert result["queue_upper_vehicles"] == 24
    assert result["stock_if_admitted_vehicles"] == 18
    assert result["queue_if_batch_stops_vehicles"] == 12
    assert result["link_receiving_m"] == pytest.approx(3 * (100 - 6.11))
    lane = result["lanes"]["edge_a_to_b_0"]
    assert lane["turn_demand_m"] == pytest.approx(2 * 6.11 + 7.51)
    assert lane["occupied_m"] == pytest.approx(3 * 6.11 + 4 * 2.31)
    substituted = raw["lanes"]["edge_a_to_b_0"]
    substituted.update(stock={"bus": 7}, queued={"bus": 5})
    heavier = evaluate(raw)
    assert heavier["stock_vehicles"] == result["stock_vehicles"]
    assert heavier["occupancy_ratio"] > result["occupancy_ratio"]


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"coverage": "PARTIAL"}, "PARTIAL_VISIBILITY"),
        ({"lanes": {}}, "PARTIAL_VISIBILITY"),
        ({"exit_open": None}, "EXIT_STATUS_UNKNOWN"),
        ({"exit_open": False}, "EXIT_BLOCKED"),
        ({"turn_batch": None}, "TURN_DEMAND_UNKNOWN"),
        ({"profile": "another"}, "STORAGE_PROFILE_MISMATCH"),
        ({"observed_at": NOW - 10}, "UNVERIFIED_OR_STALE_STORAGE"),
        ({"window_s": 1, "observed_at": NOW - 2}, "STORAGE_WINDOW_EXPIRED"),
    ],
)
def test_incomplete_or_blocked_evidence_withholds_permission(change, reason):
    result = evaluate(observation() | change)
    assert result["reason"] == reason and result["action"] != "CAN_RECEIVE"
    if reason == "EXIT_BLOCKED":
        assert (
            result["receiving_car_equivalents"] == 0
            and result["estimated_departures_vehicles"] == 0
        )


def test_spare_room_in_another_lane_cannot_serve_a_blocked_turn():
    raw = observation()
    raw["lanes"]["edge_a_to_b_0"]["entry_free_m"] = 6.11
    result = evaluate(raw)
    assert result["receiving_car_equivalents"] > 0
    assert result["reason"] == "INSUFFICIENT_RECEIVING_LANE"
    for lane in raw["lanes"].values():
        lane["entry_free_m"] = 0
    result = evaluate(raw)
    assert result["reason"] == "NO_RECEIVING_SPACE" and result["receiving_car_equivalents"] == 0
    assert result["estimated_departures_vehicles"] > 0


def test_overcapacity_is_reported_without_dropping_vehicles():
    raw = observation()
    raw["lanes"]["edge_a_to_b_0"].update(stock={"bus": 30}, queued={"bus": 30})
    out = evaluate(raw)
    assert out["reason"] == "LINK_OVERSATURATED" and out["receiving_car_equivalents"] == 0
    assert out["lanes"]["edge_a_to_b_0"]["occupancy_ratio"] > 1
    assert out["lanes"]["edge_a_to_b_0"]["stock_forecast_vehicles"] == 31


def test_only_a_verified_onward_turn_can_support_a_drain_review():
    raw = observation()
    for lane in raw["lanes"].values():
        lane["entry_free_m"] = 0
    windows = {PATH[0]: ExitWindow.model_validate(raw)}
    forecasts = {eid: {} for eid in PATH}

    def run():
        return route_storage(HCMCRoadGraph(), PATH, windows, NOW, "SUMO", forecasts)[PATH[0]]

    assert run()["action"] == "WAIT"
    windows[PATH[1]] = ExitWindow.model_validate(observation(1))
    assert run()["action"] == "DRAIN_DOWNSTREAM_FIRST"
    assert run()["drain_to_edge"] == PATH[-1] and run()["receiving_car_equivalents"] == 0
    batch = windows[PATH[1]].turn_batch["edge_b_to_c_0"]
    windows[PATH[1]].turn_batch["edge_b_to_c_0"] = {"bus": 1}
    assert run()["action"] == "WAIT"
    windows[PATH[1]].turn_batch["edge_b_to_c_0"] = batch
    windows[PATH[1]].exit_open = False
    assert run()["action"] == "WAIT"


def test_roi_measurement_preserves_unknown_lane_capacity():
    graph = HCMCRoadGraph()
    roi = {"source": "camera", "observed_at": NOW, "count": 2, "occupancy_proxy": 0.04}
    out = assess_turn(graph, *PATH[:2], None, NOW, None, roi)
    assert out["reason"] == "PARTIAL_VISIBILITY" and out["camera_roi"] == roi
    assert out["stock_vehicles"] is None and out["receiving_car_equivalents"] is None
    graph.edges[PATH[1]].closed = True
    assert assess_turn(graph, *PATH[:2], None, NOW, None, None)["action"] == "REVIEW_REROUTE"


def test_malformed_counts_or_unsupported_classes_are_rejected():
    raw = observation()
    lane = raw["lanes"]["edge_a_to_b_0"]
    lane["queued"] = {"bus": 1}
    with pytest.raises(ValidationError):
        ExitWindow.model_validate(raw)
    lane["queued"] = {}
    lane["stock"] = {"unregistered": 1}
    with pytest.raises(ValidationError):
        ExitWindow.model_validate(raw)
    assert len(fixture().pitch_cm) == 6


def test_unavailable_calibration_fails_closed(monkeypatch):
    def unavailable():
        raise FileNotFoundError("profile missing")

    monkeypatch.setattr("controller.scheduler.link_storage.fixture", unavailable)
    out = evaluate(observation())
    assert out["reason"] == "STORAGE_PROFILE_UNAVAILABLE" and out["action"] == "WAIT"
    assert out["receiving_car_equivalents"] is None
