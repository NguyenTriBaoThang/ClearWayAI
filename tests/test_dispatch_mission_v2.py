"""Tests for ClearWayAI 2.0 Dispatch Mission Domain & API (T62)."""

import time

import pytest

from controller.mission.dispatch_mission import DispatchMissionManagerV2


@pytest.fixture
def client(operator_client):
    with operator_client() as signed:
        yield signed


# Public / simulated HCMC coordinates (District 1 / Cho Ray Hospital area)
ORIGIN_HCMC = {"lat": 10.776889, "lon": 106.700806, "label": "Ben Thanh Dispatch Hub"}
SCENE_HCMC = {"lat": 10.762622, "lon": 106.660172, "label": "Ly Thuong Kiet Scene"}
HOSPITAL_HCMC = {"lat": 10.757766, "lon": 106.659632, "label": "Cho Ray Hospital"}


def test_create_two_stage_mission_and_full_lifecycle(client):
    """Verify full 2-stage lifecycle: Stage 1 (to scene) -> confirm pickup -> Stage 2 (to hospital)."""
    res = client.post(
        "/api/v2/dispatch/missions",
        json={
            "vehicle_id": "AMB-339",
            "origin": ORIGIN_HCMC,
            "scene": SCENE_HCMC,
            "hospital": HOSPITAL_HCMC,
        },
        headers={"Idempotency-Key": "test-lifecycle-001"},
    )
    assert res.status_code == 201
    data = res.json()
    mission_id = data["mission_id"]
    assert data["status"] == "RECEIVED"
    assert data["current_leg"] == "DISPATCH_TO_SCENE"
    assert data["real_actuator_permitted"] is False
    assert data["patient_picked_up"] is False

    # Stage 1 transitions: RECEIVED -> PLANNED -> PREPARING -> READY -> PASSING -> ON_SCENE
    for next_status in ["PLANNED", "PREPARING", "READY", "PASSING", "ON_SCENE"]:
        if next_status == "ON_SCENE":
            client.post(
                f"/api/v2/dispatch/missions/{mission_id}/gps", json=SCENE_HCMC
            ).raise_for_status()
        tr = client.post(
            f"/api/v2/dispatch/missions/{mission_id}/transition",
            json={"target_status": next_status, "actor": "scheduler_v2"},
        )
        assert tr.status_code == 200
        assert tr.json()["status"] == next_status

    # Confirm patient pickup -> initiates Stage 2 (SCENE_TO_HOSPITAL)
    pickup = client.post(
        f"/api/v2/dispatch/missions/{mission_id}/confirm-patient-pickup",
        json={"operator_id": "op-hcmc-01"},
    )
    assert pickup.status_code == 200
    p_data = pickup.json()
    assert p_data["current_leg"] == "SCENE_TO_HOSPITAL"
    assert p_data["patient_picked_up"] is True
    assert p_data["status"] == "PLANNED"
    assert p_data["route_version"] == 2

    # Stage 2 transitions: PLANNED -> PREPARING -> PASSING -> RECOVERY -> CLOSED
    for next_status in ["PREPARING", "READY", "PASSING", "RECOVERY", "CLOSED"]:
        if next_status == "RECOVERY":
            client.post(
                f"/api/v2/dispatch/missions/{mission_id}/gps", json=HOSPITAL_HCMC
            ).raise_for_status()
        tr = client.post(
            f"/api/v2/dispatch/missions/{mission_id}/transition",
            json={"target_status": next_status, "actor": "scheduler_v2"},
        )
        assert tr.status_code == 200
        assert tr.json()["status"] == next_status

    # Inspect history & audit trail
    hist = client.get(f"/api/v2/dispatch/missions/{mission_id}")
    assert hist.status_code == 200
    assert len(hist.json()["audit_trail"]) >= 11


def test_stage_2_blocked_without_on_scene_or_hospital(client):
    """Stage 2 cannot start before ON_SCENE and cannot start without hospital coordinates."""
    res = client.post(
        "/api/v2/dispatch/missions",
        json={
            "vehicle_id": "AMB-115",
            "origin": ORIGIN_HCMC,
            "scene": SCENE_HCMC,
        },
    )
    assert res.status_code == 201
    mission_id = res.json()["mission_id"]

    # Cannot confirm pickup while RECEIVED
    early = client.post(
        f"/api/v2/dispatch/missions/{mission_id}/confirm-patient-pickup",
        json={"operator_id": "op-01"},
    )
    assert early.status_code == 409

    # Move to ON_SCENE
    client.post(f"/api/v2/dispatch/missions/{mission_id}/gps", json=SCENE_HCMC).raise_for_status()
    for st in ["PLANNED", "READY", "PASSING", "ON_SCENE"]:
        client.post(
            f"/api/v2/dispatch/missions/{mission_id}/transition",
            json={"target_status": st},
        )

    # Still fails without hospital
    no_hosp = client.post(
        f"/api/v2/dispatch/missions/{mission_id}/confirm-patient-pickup",
        json={"operator_id": "op-01"},
    )
    assert no_hosp.status_code == 422


def test_wgs84_validation_and_swapped_lon_lat(client):
    """Reject out-of-range coordinates and swapped (lon, lat) order."""
    # Swapped HCMC (lat=106.7, lon=10.7)
    res_swapped = client.post(
        "/api/v2/dispatch/missions",
        json={
            "vehicle_id": "AMB-339",
            "origin": {"lat": 106.700806, "lon": 10.776889},
            "scene": SCENE_HCMC,
        },
    )
    assert res_swapped.status_code == 422

    # Out of WGS84 bounds
    res_oob = client.post(
        "/api/v2/dispatch/missions",
        json={
            "vehicle_id": "AMB-339",
            "origin": {"lat": 95.0, "lon": 106.7},
            "scene": SCENE_HCMC,
        },
    )
    assert res_oob.status_code == 422


def test_unauthorized_vehicle_and_real_priority_forbidden(client):
    """Reject unauthorized vehicle and reject any client trying to grant real public priority."""
    res_unauth = client.post(
        "/api/v2/dispatch/missions",
        json={
            "vehicle_id": "CIVILIAN-CAR-999",
            "origin": ORIGIN_HCMC,
            "scene": SCENE_HCMC,
        },
    )
    assert res_unauth.status_code == 403

    res_real = client.post(
        "/api/v2/dispatch/missions",
        json={
            "vehicle_id": "AMB-339",
            "origin": ORIGIN_HCMC,
            "scene": SCENE_HCMC,
            "grant_real_priority": True,
        },
    )
    assert res_real.status_code == 403


def test_idempotency_retry_and_conflict(client):
    """Same idempotency key + payload returns existing mission; different payload returns 409."""
    key = "idem-retry-key-777"
    r1 = client.post(
        "/api/v2/dispatch/missions",
        json={"vehicle_id": "AMB-339", "origin": ORIGIN_HCMC, "scene": SCENE_HCMC},
        headers={"Idempotency-Key": key},
    )
    assert r1.status_code == 201
    m1_id = r1.json()["mission_id"]

    # Retry with same payload
    r2 = client.post(
        "/api/v2/dispatch/missions",
        json={"vehicle_id": "AMB-339", "origin": ORIGIN_HCMC, "scene": SCENE_HCMC},
        headers={"Idempotency-Key": key},
    )
    assert r2.status_code == 201
    assert r2.json()["mission_id"] == m1_id
    assert r2.json()["idempotent_replay"] is True

    # Conflict with different payload
    r3 = client.post(
        "/api/v2/dispatch/missions",
        json={"vehicle_id": "FIRE-01", "origin": ORIGIN_HCMC, "scene": SCENE_HCMC},
        headers={"Idempotency-Key": key},
    )
    assert r3.status_code == 409


def test_cancellation_invalid_transition_gps_and_expiry(client):
    """Verify cancellation, invalid transitions, simulated GPS updates, and TTL expiry."""
    # 1. GPS update + cancellation
    r1 = client.post(
        "/api/v2/dispatch/missions",
        json={"vehicle_id": "AMB-101", "origin": ORIGIN_HCMC, "scene": SCENE_HCMC},
    )
    mid = r1.json()["mission_id"]

    gps = client.post(
        f"/api/v2/dispatch/missions/{mid}/gps",
        json={"lat": 10.771, "lon": 106.685, "speed_kmh": 54.5, "heading_deg": 240.0},
    )
    assert gps.status_code == 200
    assert gps.json()["current_gps"]["speed_kmh"] == 54.5

    # Invalid transition RECEIVED -> CLOSED directly
    bad_tr = client.post(
        f"/api/v2/dispatch/missions/{mid}/transition",
        json={"target_status": "CLOSED"},
    )
    assert bad_tr.status_code == 409

    # Cancel mission
    cancel = client.post(
        f"/api/v2/dispatch/missions/{mid}/cancel",
        json={"actor": "op-02", "reason": "Duplicate emergency call"},
    )
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "CANCELLED"

    # 2. Expiry check
    mgr = DispatchMissionManagerV2()
    m_exp, _ = mgr.create_mission(
        vehicle_id="AMB-339",
        origin=mgr._missions[next(iter(mgr._missions))].origin
        if mgr._missions
        else __import__(
            "controller.mission.dispatch_mission", fromlist=["GeoCoordinate"]
        ).GeoCoordinate(10.776889, 106.700806),
        scene=__import__(
            "controller.mission.dispatch_mission", fromlist=["GeoCoordinate"]
        ).GeoCoordinate(10.762622, 106.660172),
        ttl_sec=0.05,
    )
    time.sleep(0.08)
    assert m_exp.is_expired is True
