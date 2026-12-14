"""Signed console command, reconnect and read-only mode regressions."""

import os
import secrets
import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from apps.api.src import dispatch_access
from apps.api.src.config import settings
from apps.api.src.dispatch_runtime import dispatch_manager_v2, hcmc_graph, reservation_manager
from apps.api.src.main import app
from apps.api.src.routers.command_center import BASE

CREATE = BASE + "/missions"
PAYLOAD = {
    "mode": "SIMULATION",
    "vehicle_id": "AMB-115",
    "origin": {"lat": 10.776889, "lon": 106.700806},
    "scene": {"lat": 10.762622, "lon": 106.660172},
    "hospital": {"lat": 10.757766, "lon": 106.659632},
}


def create(client, **overrides):
    headers = {"Idempotency-Key": secrets.token_hex(16)}
    resp = client.post(CREATE, json=PAYLOAD | overrides, headers=headers)
    assert resp.status_code == 201, resp.text
    duplicate = client.post(CREATE, json=PAYLOAD | overrides, headers=headers)
    assert duplicate.json()["mission"]["mission_id"] == resp.json()["mission"]["mission_id"]
    return resp.json()


def act(client, state, action, code=200, **kwargs):
    body = {
        "mode": "SIMULATION",
        "revision": state["revision"],
        "route_id": state["plan"]["route_id"],
        "route_version": state["plan"]["route_version"],
    } | kwargs
    resp = client.post(f"{CREATE}/{state['mission']['mission_id']}/{action}", json=body)
    assert resp.status_code == code, resp.text
    return resp.json()


def proof(path):
    stamp, nonce = str(int(time.time())), secrets.token_hex(16)
    return {
        "x-dispatch-time": stamp,
        "x-dispatch-nonce": nonce,
        "x-dispatch-signature": dispatch_access.signature(
            os.environ["CLEARWAY_DEMO_OPERATOR_KEY"],
            dispatch_access.access.boot,
            "WS",
            path,
            b"",
            stamp,
            nonce,
        ),
    }


def test_signed_stream_and_two_legs(operator_client):
    with operator_client() as client:
        first = create(client)
        assert first["lock_until"] and first["plan"]["readiness"]["state"] == "UNKNOWN"
        path = "/ws/v2/dispatch/" + first["mission"]["mission_id"]
        signature = proof(path)
        with client.websocket_connect(path) as ws:
            ws.send_json(signature)
            start = ws.receive_json()
            assert (start["event"], start["version"], start["sequence"]) == ("snapshot", 1, 1)
            assert start["data"]["revision"] == first["revision"]
            moving = act(client, first, "depart")
            update = ws.receive_json()
            assert update["sequence"] == 2 and update["event"] == "mission"
            assert update["data"]["mission"]["status"] == "PASSING"
        act(client, first, "depart", 409)
        scene = act(client, moving, "arrive")
        assert scene["mission"]["status"] == "ON_SCENE" and scene["lock_until"] is None
        second = act(client, scene, "pickup")
        assert second["plan"]["route_version"] == 2
        with client.websocket_connect(path) as ws:
            ws.send_json(proof(path))
            fresh = ws.receive_json()
            assert fresh["sequence"] == 1 and fresh["data"]["revision"] == second["revision"]
        with client.websocket_connect(path) as ws, pytest.raises(WebSocketDisconnect):
            ws.send_json(signature)
            ws.receive_json()
        end = act(client, act(client, second, "depart"), "arrive")
        assert end["plan"]["status"] == "RECOVERY" and end["lock_until"] is None
        assert act(client, end, "close")["mission"]["status"] == "CLOSED"


def test_reroute_and_cancel(operator_client):
    with operator_client() as client:
        state = create(client)
        act(client, state, "approve", 409)
        act(client, state, "depart", 409, route_version=42)
        for expected in ["HOLD_SOFT_RESERVATION", "AWAITING_OPERATOR_CONFIRMATION"]:
            state = act(client, state, "check", node_id="n_thd_nguyen_cu_trinh")
            assert state["mission"]["audit_trail"][-1]["event_type"] == expected
        new = act(client, state, "approve")
        assert new["plan"]["route_version"] == 2
        act(client, new, "cancel", 422)
        stop = act(client, new, "cancel", reason="End exercise")
        assert stop["mission"]["status"] == "CANCELLED" and stop["lock_until"] is None


def test_traffic_review_rechecks_and_swaps_once(operator_client):
    with operator_client() as client:
        state = create(client)
        mid = state["mission"]["mission_id"]
        old = reservation_manager.get_reservation(mid)
        slow = {"e_ntmk_1": {"observed_at": state["as_of"], "simulated_kmh": 5}}

        def check(state, traffic):
            return act(client, state, "check", node_id="n_benthanh", traffic=traffic)

        one = check(state, slow)
        act(client, one, "approve", 409)
        reset = check(one, {})
        assert reset["route_review"]["ticks"] == 0
        two = check(check(reset, slow), slow)
        assert two["route_review"]["pending"] and old.soft_locked
        with pytest.MonkeyPatch.context() as patch:
            patch.setitem(old.review, "as_of", time.time() - 16)
            act(client, two, "approve", 409)
            assert old.soft_locked
        act(client, one, "approve", 409)
        approved = act(client, two, "approve")
        assert approved["plan"]["route_edges"] == two["route_review"]["proposed"]["edge_ids"]
        assert approved["mission"]["route_version"] == approved["plan"]["route_version"] == 2
        assert not old.soft_locked and reservation_manager.get_reservation(mid).soft_locked
        act(client, two, "approve", 409)
        act(client, approved, "cancel", reason="End exercise")


def test_closed_route_and_lost_gps_do_not_publish_unreviewed_paths(operator_client, monkeypatch):
    with operator_client() as client:
        state = create(client)
        mid = state["mission"]["mission_id"]
        old = reservation_manager.get_reservation(mid)
        closed = {"closed": True, "observed_at": state["as_of"]}
        blocked = act(
            client,
            state,
            "check",
            node_id="n_benthanh",
            traffic=dict.fromkeys(hcmc_graph.adjacency["n_benthanh"], closed),
        )
        assert blocked["plan"]["status"] == "NO_FEASIBLE_ROUTE"
        act(client, blocked, "approve", 409)
        act(client, blocked, "depart", 409)
        check = act(client, blocked, "check", node_id="n_benthanh", traffic={"e_ntmk_1": closed})
        assert check["route_review"]["pending"] and check["plan"]["status"] == "ROUTE_BLOCKED"
        act(client, check, "depart", 409)
        with monkeypatch.context() as context:
            context.setattr(hcmc_graph.edges["e_thd_1"], "closed", True)
            act(client, check, "approve", 409)
        dispatch_manager_v2.get_mission(mid).current_gps = None
        act(client, check, "approve", 409)
        assert old.soft_locked and reservation_manager.get_reservation(mid) is old
        fresh = act(client, check, "check", node_id="n_benthanh")
        approved = act(client, fresh, "approve")
        assert "e_ntmk_1" not in approved["plan"]["route_edges"]
        act(client, approved, "cancel", reason="End exercise")


def test_readonly_and_validation(operator_client, monkeypatch):
    with operator_client() as client:
        assert client.get(BASE + "?mode=PUBLIC").status_code == 422
        h = {"Idempotency-Key": "test"}
        for mode in ("OBSERVE", "REPLAY"):
            assert client.get(BASE + "?mode=" + mode).status_code == 200
            assert client.post(CREATE, json=PAYLOAD | {"mode": mode}, headers=h).status_code == 422
        for change in (
            {"scene": PAYLOAD["origin"]},
            {"scene": {"lat": 0, "lon": 0}},
            {"grant_real_priority": True},
        ):
            assert client.post(CREATE, json=PAYLOAD | change, headers=h).status_code == 422
        state = create(client, hospital=None)
        scene = act(client, act(client, state, "depart"), "arrive")
        act(client, scene, "pickup", 409)
        assert act(client, scene, "recover")["plan"]["status"] == "RECOVERY"
        monkeypatch.setattr(settings, "SAFETY_MODE", "OBSERVE")
        assert client.get(BASE + "?mode=SIMULATION").status_code == 403
        assert client.post(CREATE, json=PAYLOAD, headers=h).status_code == 403
        act(client, state, "cancel", 403, reason="denied")
    with TestClient(app) as anonymous:
        assert anonymous.post(CREATE, json=PAYLOAD).status_code == 401


def test_scene_detour_dwell_and_hospital_replacement(operator_client, monkeypatch):
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now)
    with operator_client() as client:
        first = create(client)
        mid = first["mission"]["mission_id"]
        moving = act(client, first, "depart")
        check = act(
            client,
            moving,
            "check",
            node_id="n_benthanh",
            traffic={"e_ltk_1": {"observed_at": now, "scene_access": False}},
        )
        assert check["plan"]["status"] == "ROUTE_BLOCKED"
        act(client, check, "arrive", 409)
        diversion = act(client, check, "approve")
        zone = diversion["plan"]["scene_zone"]
        assert zone["approach"] == ["e_ltk_2_rev"]
        assert zone["route_access"] == ["e_ltk_2_rev"]
        assert set(zone["egress"]) == {"e_ltk_1_rev", "e_ltk_2"}
        now += 24
        scene = act(client, diversion, "arrive")
        assert scene["lock_until"] is None
        assert scene["plan"]["scene_zone"]["legs"][1]["travel_s"] is None
        for status in ("PLANNED", "PREPARING", "RECOVERY", "CLOSED"):
            assert (
                client.post(
                    f"/api/v2/dispatch/missions/{mid}/transition", json={"target_status": status}
                ).status_code
                == 409
            )
        waiting = act(client, scene, "unavailable")
        act(client, waiting, "pickup", 409)
        act(client, waiting, "destination", 422, node_id="n_alley_mid")
        changed = act(client, waiting, "destination", node_id="n_3t2_ltk")
        act(client, changed, "destination", 409, node_id="n_choray")
        now += 19
        resumed = client.get(f"{CREATE}/{mid}").json()
        assert resumed["mission"]["status"] == "ON_SCENE"
        assert not resumed["mission"]["patient_picked_up"]
        assert resumed["plan"]["scene_zone"]["dwell_s"] == 19
        act(client, resumed, "pickup", 409)
        away = act(client, resumed, "locate", node_id="n_choray")
        assert away["plan"]["scene_zone"]["fix"] == "OUTSIDE"
        act(client, away, "pickup", 409)
        stop = act(client, away, "locate", node_id="n_ltk_scene")
        second = act(client, stop, "pickup")
        act(client, stop, "pickup", 409)
        assert second["plan"]["route_edges"] == ["e_ltk_1_rev"]
        assert second["plan"]["route_version"] == 3
        assert second["plan"]["scene_zone"]["route_access"] == ["e_ltk_1_rev"]
        restricted = act(
            client,
            second,
            "check",
            node_id="n_ltk_scene",
            traffic={
                "e_ltk_1_rev": {"observed_at": now, "scene_access": False},
                "e_ltk_2": {"observed_at": now, "scene_access": False},
            },
        )
        assert restricted["plan"]["status"] == "NO_FEASIBLE_ROUTE"
        act(client, restricted, "depart", 409)
        second = act(client, restricted, "check", node_id="n_ltk_scene", traffic={})
        trip = act(client, second, "depart")
        now += 11
        done = act(client, act(client, trip, "arrive"), "close")
        zone = done["plan"]["scene_zone"]
        assert zone["dwell_s"] == 19 and zone["pickup_at"] == now - 11
        assert [leg["travel_s"] for leg in zone["legs"]] == [24, 11]
        assert [leg["reroutes"] for leg in zone["legs"]] == [1, 0]
        assert done["mission"]["status"] == "CLOSED" and done["lock_until"] is None


def test_transport_hold_redirect_and_cancel(operator_client):
    with operator_client() as client:
        scene = act(client, act(client, create(client), "depart"), "arrive")
        trip = act(client, act(client, scene, "pickup"), "depart")
        mid = trip["mission"]["mission_id"]
        old = reservation_manager.get_reservation(mid)
        act(client, trip, "destination", 422, node_id="n_alley_mid")
        assert old.soft_locked
        hold = act(client, trip, "unavailable")
        assert hold["plan"]["status"] == "HOSPITAL_UNAVAILABLE" and not old.soft_locked
        act(client, hold, "arrive", 409)
        act(client, hold, "destination", 422, node_id="n_ltk_scene")
        fix = act(client, hold, "locate", node_id="n_3t2_ltk")
        active = act(client, fix, "destination", node_id="n_3t2_caothang")
        assert active["plan"]["route_edges"] == ["e_3t2_2_rev"]
        assert active["plan"]["status"] == "TRACKING"
        act(client, active, "cancel", 422, patient_name="forbidden")
        cancelled = act(client, active, "cancel", reason="not-for-audit")
        assert "not-for-audit" not in str(cancelled)
        assert cancelled["lock_until"] is None
        leg = cancelled["plan"]["scene_zone"]["legs"][1]
        assert leg["travel_s"] is None and leg["reroutes"] == 1
        act(client, cancelled, "destination", 409, node_id="n_3t2_ltk")


def test_stop_rejects_motion_and_closed_egress(operator_client):
    with operator_client() as client:
        moving = act(client, create(client), "depart")
        mid = moving["mission"]["mission_id"]
        base = f"/api/v2/dispatch/missions/{mid}"
        client.post(base + "/gps", json=PAYLOAD["scene"] | {"speed_kmh": 25}).raise_for_status()
        assert (
            client.post(base + "/transition", json={"target_status": "ON_SCENE"}).status_code == 409
        )
        act(client, client.get(f"{CREATE}/{mid}").json(), "cancel", reason="Moving")
        state = act(client, create(client), "depart")
        mid = state["mission"]["mission_id"]
        base = f"/api/v2/dispatch/missions/{mid}"
        state = act(
            client,
            state,
            "check",
            node_id="n_benthanh",
            traffic=dict.fromkeys(
                ["e_ltk_1_rev", "e_ltk_2"], {"observed_at": state["as_of"], "closed": True}
            ),
        )
        scene = act(client, state, "arrive")
        assert not scene["plan"]["scene_zone"]["egress"]
        act(client, scene, "pickup", 422)
        assert (
            client.post(base + "/confirm-patient-pickup", json={"operator_id": "op"}).status_code
            == 422
        )
        assert not dispatch_manager_v2.get_mission(mid).patient_picked_up
        act(client, scene, "cancel", reason="No egress")


def test_signed_transition_cannot_skip_blocked_scene_approach(operator_client):
    with operator_client() as client:
        moving = act(client, create(client), "depart")
        mid = moving["mission"]["mission_id"]
        base = f"/api/v2/dispatch/missions/{mid}"
        blocked = act(
            client,
            moving,
            "check",
            node_id="n_benthanh",
            traffic={"e_ltk_1": {"observed_at": moving["as_of"], "scene_access": False}},
        )
        assert blocked["plan"]["status"] == "ROUTE_BLOCKED"
        client.post(base + "/gps", json=PAYLOAD["scene"]).raise_for_status()
        denied = client.post(base + "/transition", json={"target_status": "ON_SCENE"})
        assert denied.status_code == 409 and "directed access" in denied.text
        client.post(base + "/cancel", json={}).raise_for_status()
