"""T74 policy boundaries and the movement-level SUMO safety review."""

import pytest

from controller.safety.signal_safety_gateway import SignalSafetyGateway
from controller.scheduler.dispatch_planner import SideQueue
from controller.scheduler.inflow_gating import (
    CYCLE_S,
    ESCAPE,
    FEEDER,
    PROGRAM,
    RECEIVER,
    GateObservation,
    InflowGate,
)


@pytest.fixture
def gate():
    return InflowGate(SignalSafetyGateway())


def request(stamp=100):
    return {
        "mission_id": "m1",
        "route_id": "r1",
        "now": stamp,
        "active": True,
        "source": "SUMO",
        "obs": GateObservation(
            program_id=PROGRAM,
            observed_at=stamp,
            service_start_at=stamp,
            phase="WEST_ALL_RED",
            all_red_elapsed_s=2.5,
            oldest_wait_s=15,
            arrivals_upper=1,
            service_vps_lower=0.5,
            pedestrian_clear=True,
            other_priority_clear=True,
            alternate_access_open=True,
            egress_open=True,
        ),
        "row": {
            "state": "ACTIVE",
            "reservation": {"expires_at": stamp + 10},
            "downstream": {
                "from_sumo_edge": "edge_west_to_a",
                "to_sumo_edge": RECEIVER,
                "action": "CAN_RECEIVE",
                "valid_until": stamp + 10,
                "lanes": {
                    "edge_a_to_b_0": {
                        "estimated_departures_vehicles": 2,
                        "queue_forecast_vehicles": 3,
                    }
                },
            },
        },
        "onward": {
            "from_sumo_edge": RECEIVER,
            "to_sumo_edge": "edge_b_to_c",
            "lanes": {"edge_b_to_c_0": {"turn_demand_m": 12}},
            "action": "CAN_RECEIVE",
            "valid_until": stamp + 10,
        },
        "side": SideQueue(observed_at=stamp, queued_vehicles=3, storage_vehicles=20),
    }


def test_only_one_bounded_prefix_per_opportunity(gate):
    req = request()
    first = gate.evaluate(**req)
    assert (first["action"], first["starts_at"], first["ends_at"]) == ("DEFER_TURN", 100, 106)
    assert first["preserved_movement"] == [FEEDER, ESCAPE] and not first["real_actuator_permitted"]
    assert gate.evaluate(**(req | {"now": 103})) == first
    assert len(gate.history["m1"]) == 1
    release = gate.evaluate(**(req | {"now": 109}))
    assert (release["reason"], release["ends_at"], release["duration_s"]) == (
        "MAX_HOLD_REACHED",
        106,
        6,
    )
    assert gate.evaluate(**request(110))["reason"] == "PROTECTED_SERVICE_DUE"
    assert gate.evaluate(**request(100 + CYCLE_S))["action"] == "DEFER_TURN"


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("program_id", "user_program", "NO_APPROVED_PHASE_PLAN"),
        ("phase", "OTHER", "OUTSIDE_SERVICE_BOUNDARY"),
        ("pedestrian_clear", False, "PEDESTRIAN_CLEARANCE"),
        ("pedestrian_clear", None, "PEDESTRIAN_CLEARANCE"),
        ("other_priority_clear", None, "EMERGENCY_PRIORITY_CONFLICT"),
        ("alternate_access_open", False, "ACCESS_OR_EGRESS_UNVERIFIED"),
        ("egress_open", None, "ACCESS_OR_EGRESS_UNVERIFIED"),
        ("observed_at", 93, "GATE_TELEMETRY_STALE"),
        ("all_red_elapsed_s", 1, "ALL_RED_INCOMPLETE"),
        ("oldest_wait_s", 50, "SIDE_WAIT_LIMIT"),
        ("service_vps_lower", 0.2, "SIDE_WAIT_LIMIT"),
        ("arrivals_upper", 7, "SIDE_SPILLBACK_RISK"),
    ],
)
def test_observation_veto(gate, field, value, reason):
    req = request()
    setattr(req["obs"], field, value)
    result = gate.evaluate(**req)
    assert (result["action"], result["reason"], result["duration_s"]) == ("BLOCKED", reason, 0)


@pytest.mark.parametrize(
    ("target", "change", "reason"),
    [
        ("onward", {"action": "WAIT"}, "NO_VERIFIED_DRAIN"),
        ("onward", {"valid_until": 105}, "NO_VERIFIED_DRAIN"),
        ("lane", {"estimated_departures_vehicles": 0}, "NO_VERIFIED_DRAIN"),
        ("lane", {"queue_forecast_vehicles": 0}, "NO_BACKLOG"),
        ("row", {"reservation": None}, "LOCAL_WINDOW_UNAVAILABLE"),
    ],
)
def test_withdraw_active_gate_when_drain_or_lease_disappears(gate, target, change, reason):
    req = request()
    assert gate.evaluate(**req)["action"] == "DEFER_TURN"
    (
        req["row"]["downstream"]["lanes"]["edge_a_to_b_0"] if target == "lane" else req[target]
    ).update(change)
    release = gate.evaluate(**(req | {"now": 102}))
    assert (release["action"], release["reason"], release["duration_s"]) == ("RELEASE", reason, 2)
    assert gate.evaluate(**request(103))["reason"] == "PROTECTED_SERVICE_DUE"


def test_contention_route_replacement_and_source(gate):
    req = request()
    assert gate.evaluate(**(req | {"source": "CAMERA"}))["action"] == "BLOCKED"
    assert gate.evaluate(**(req | {"active": False}))["action"] == "NOMINAL"
    gate.evaluate(**req)
    moved = gate.evaluate(**(req | {"now": 101, "route_id": "r2"}))
    assert moved["action"] == "RELEASE" and moved["route_id"] == "r1"
    req = request(100 + CYCLE_S)
    gate.evaluate(**req)
    req["row"].update(state="MONITORING", reservation=None, reason="SIGNAL_ALREADY_RESERVED")
    assert gate.evaluate(**(req | {"mission_id": "m2"}))["action"] == "BLOCKED"
    assert gate.history["m1"][-1]["reason"] == "COMPETING_DISPATCH" and gate.owner is None


def test_pedestrian_clearance_withdrawn_during_hold(gate):
    req = request()
    gate.evaluate(**req)
    req["obs"].pedestrian_clear = False
    req["obs"].observed_at = 102
    req["obs"].phase = "SOUTH_DEFER_PREFIX"
    release = gate.evaluate(**(req | {"now": 102}))
    assert (release["action"], release["reason"], release["ends_at"]) == (
        "RELEASE",
        "PEDESTRIAN_CLEARANCE",
        102,
    )


CYCLE = [(10, "Gr"), (4, "yr"), (3, "rr"), (10, "rG"), (4, "ry"), (3, "rr")]


def test_gateway_accepts_protected_cycle():
    SignalSafetyGateway().review_sumo_cycle(CYCLE, ["west", "south"], ["10", "01"])


@pytest.mark.parametrize(
    ("index", "stage", "origins"),
    [
        (0, (10, "GG"), ["west", "south"]),
        (0, (10, "GG"), ["west", "west"]),
        (0, (9, "Gr"), ["west", "south"]),
        (1, (2, "yr"), ["west", "south"]),
        (1, (4, "rr"), ["west", "south"]),
        (2, (1, "rr"), ["west", "south"]),
    ],
)
def test_gateway_rejects_conflicts_and_incomplete_clearance(index, stage, origins):
    phases = CYCLE.copy()
    phases[index] = stage
    with pytest.raises(ValueError):
        SignalSafetyGateway().review_sumo_cycle(phases, origins, ["10", "01"])
