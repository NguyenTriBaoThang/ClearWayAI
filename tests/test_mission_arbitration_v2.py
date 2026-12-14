"""Multi-EV reservations, approval, bounded waiting and measured SUMO traces."""

import json
from itertools import combinations, product

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from apps.api.src.main import app
from apps.api.src.routers import arbitration
from controller.scheduler.mission_arbitration import (
    FLEET,
    MOVEMENTS,
    Batch,
    dimensions,
    schedule,
    service_seconds,
)
from simulation.experiments.evaluate_mission_arbitration import OUTPUT, binary, exercise

WIDTHS = {e: 3.2 for a, b, _ in MOVEMENTS.values() for e in (a, b)}
BASE = arbitration.BASE


def batch(*directions):
    return Batch.model_validate(
        {
            "mode": "SIMULATION",
            "max_wait_s": 60,
            "requests": [
                {"vehicle": v, "priority": p, "approach": d, "expires_s": 90}
                for d, v, p in zip(directions, FLEET, (2, 1, 3), strict=False)
            ],
        }
    )


def test_every_three_vehicle_order_is_atomic_and_covers_all_approaches():
    for directions in product(MOVEMENTS, repeat=3):
        request = batch(*directions)
        plan = schedule(request, WIDTHS)
        assert plan["status"] == "AWAITING_APPROVAL" and not plan["real_actuator_permitted"]
        assert {s["approach"] for s in plan["stages"]} == set(MOVEMENTS)
        assert [s["priority"] for s in plan["slots"]] == [1, 2, 3]
        for a, b in combinations(plan["slots"], 2):
            assert a["end_s"] <= b["start_s"] <= request.max_wait_s
            assert a["segments"][1] == b["segments"][1] == "node_a"
            if a["approach"] != b["approach"]:
                assert b["start_s"] - a["end_s"] >= 7


@pytest.mark.parametrize(
    ("other", "reason"),
    [("WEST", "SHARED_SEGMENTS"), ("EAST", "OPPOSING_APPROACHES"), ("SOUTH", "CROSSING")],
)
def test_priority_and_deadlines_reorder_or_reject_entire_cycle(other, reason):
    demand = batch("WEST", other)
    plan = schedule(demand, WIDTHS)
    assert plan["conflicts"][0]["reason"] == reason
    assert plan["slots"][0]["vehicle"] == "AMB-339"
    demand.requests[0].expires_s = 12
    assert schedule(demand, WIDTHS)["reason"] == "DEADLINE_REORDER"
    assert schedule(demand, WIDTHS)["slots"][0]["vehicle"] == "AMB-115"
    demand.max_wait_s = 5
    blocked = schedule(demand, WIDTHS)
    assert blocked["status"] == "BLOCKED" and not blocked["slots"] and not blocked["stages"]
    demand.requests[0].cancelled = True
    assert schedule(demand, WIDTHS)["slots"][0]["start_s"] == 0
    demand.requests[1].expires_s = 0
    assert schedule(demand, WIDTHS)["status"] == "RELEASED"


def test_equal_tiers_minimize_worst_wait_and_preserve_input_order_for_ties():
    demand = batch("WEST", "SOUTH", "WEST")
    for item in demand.requests:
        item.priority = 2
    slots = schedule(demand, WIDTHS)["slots"]
    assert [s["vehicle"] for s in slots] == ["AMB-339", "AMB-115", "FIRE-01"]
    assert slots[-1]["start_s"] == 31
    pair = batch("WEST", "SOUTH")
    pair.requests[0].priority = pair.requests[1].priority
    assert schedule(pair, WIDTHS)["slots"][0]["vehicle"] == "AMB-115"


def test_vehicle_dimensions_and_closed_input_schema():
    fire = dimensions()["emergency_fire"]
    assert service_seconds(fire, 3.2) > service_seconds(dimensions()["emergency_ambulance"], 3.2)
    for size in [fire | {"height": 4.5}, fire | {"length": 11.5}, fire | {"width": 3.0}]:
        with pytest.raises(ValueError):
            service_seconds(size, 3.2)
    source = batch("WEST", "SOUTH").model_dump()
    for change in (
        {"vehicle": "AMB-115"},
        {"priority": 0},
        {"patient": "forbidden"},
        {"approach": "unknown"},
    ):
        with pytest.raises(ValidationError):
            Batch.model_validate(
                source | {"requests": [source["requests"][0], source["requests"][1] | change]}
            )


def test_signed_review_binds_only_latest_unexpired_order(operator_client, monkeypatch):
    data = batch("WEST", "SOUTH").model_dump()
    with TestClient(app) as anonymous:
        assert anonymous.post(BASE + "/review", json=data).status_code == 401
    calls = []

    def run(batch, approved=None):
        calls.append(approved)
        return schedule(batch, WIDTHS) | {
            "as_of": 100,
            "status": "COMPLETED" if approved else "AWAITING_APPROVAL",
        }

    monkeypatch.setattr(arbitration, "exercise", run)
    with operator_client() as client:

        def proposal():
            response = client.post(BASE + "/review", json=data)
            assert response.headers["cache-control"] == "no-store"
            return {"mode": "SIMULATION", "proposal_id": response.json()["proposal_id"]}

        def approve(body):
            return client.post(BASE + "/approve", json=body)

        first = proposal()
        data["requests"][1]["cancelled"] = True
        current = proposal()
        assert approve(first).status_code == 409
        assert approve(current | {"slots": []}).status_code == 422
        assert calls == [None, None]
        assert approve(current).json()["status"] == "COMPLETED"
        assert len(calls[-1]["slots"]) == 1
        assert approve(current).status_code == 409
        old = proposal()
        boot, token, _, request, plan = arbitration.pending
        monkeypatch.setattr(arbitration, "pending", (boot, token, 0, request, plan))
        assert approve(old).status_code == 409


def test_measured_replay_complete_and_excludes_cancelled_or_expired():
    cases = {item["case"]: item for item in json.loads(OUTPUT.read_text())}
    assert set(cases) == {
        "crossing",
        "opposing",
        "shared",
        "three",
        "cancelled",
        "expired",
        "deadlock",
    }
    assert cases.pop("deadlock")["status"] == "BLOCKED"
    for item in cases.values():
        obs = item["observed"]
        assert obs["verified_tls_steps"] > 0 and obs["overlaps"] == obs["collisions"] == 0
        assert item["mode"] == "SIMULATION" and item["as_of"] and item["source"] == "SUMO_NODE_A"
        assert {t["vehicle"] for t in obs["trips"]} == {
            r["vehicle"] for r in item["requests"] if r["status"] == "REQUESTED"
        }
        assert obs["max_wait_scheduled"] <= item["max_wait_s"]
        delays = []
        for trip, slot in zip(obs["trips"], item["slots"], strict=True):
            assert trip["vehicle"] == slot["vehicle"]
            assert slot["start_s"] <= trip["entered_s"] < trip["arrival_s"] <= slot["end_s"]
            assert trip["delay_s"] == pytest.approx(trip["staging_s"] + trip["time_loss_s"])
            delays.append(trip["delay_s"])
        assert obs["delay_gap_s"] == pytest.approx(max(delays) - min(delays))


def test_real_signed_sumo_approval_and_changed_window_rejection(operator_client):
    try:
        binary("sumo")
        binary("netconvert")
    except FileNotFoundError:
        pytest.skip("Requires local SUMO")
    demand = batch("WEST", "SOUTH", "WEST")
    with operator_client() as client:
        plan = client.post(BASE + "/review", json=demand.model_dump()).json()
        assert "observed" not in plan
        response = client.post(
            BASE + "/approve", json={"mode": "SIMULATION", "proposal_id": plan["proposal_id"]}
        )
        assert response.status_code == 200, response.text
        assert len(response.json()["observed"]["trips"]) == 3
    altered = exercise(demand)
    altered["slots"][0]["end_s"] += 1
    with pytest.raises(ValueError, match="Proposal changed"):
        exercise(demand, altered)
