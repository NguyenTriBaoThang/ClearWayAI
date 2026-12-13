"""Signed console command, reconnect and read-only mode regressions."""

import os
import secrets
import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from apps.api.src import dispatch_access
from apps.api.src.config import settings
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
