"""T103 offline acceptance. The only active transport in these tests is MockTransport."""

import io
import json
import secrets
import sys
import time
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from apps.api.src import dispatch_access, dispatch_runtime
from apps.api.src import shadow_pilot as pilot
from apps.api.src.config import settings
from apps.api.src.main import app
from apps.api.src.routers import corridor, shadow
from scripts import dispatch_request

ROOT = Path(__file__).resolve().parents[1]
BASE = "/api/v2/shadow"
FIXTURES = json.loads((ROOT / "data/pilots/shadow_v1/samples.json").read_text())
HOST = "observation.example"
PIN = "93.184.216.34"


def test_contracts_and_fixtures_match():
    path = ROOT / "packages/shared/schemas"
    assert json.loads((path / "ShadowObservation.json").read_text()) == pilot.samples.json_schema()
    assert (
        json.loads((path / "ShadowApproval.json").read_text()) == pilot.Approval.model_json_schema()
    )
    for raw in FIXTURES:
        assert pilot.samples.validate_python(raw).model_dump() == raw
        assert raw["provenance"] == "FIXTURE"
    paths = app.openapi()["paths"]
    assert {method for p in paths if p.startswith(BASE) for method in paths[p]} == {"get"}
    assert not any(
        hasattr(pilot.AggregateReader, name) for name in ("command", "write", "publish", "step")
    )


def reply(raw):
    return httpx.Response(
        200,
        headers={"content-type": "application/json"},
        stream=httpx.ByteStream(json.dumps(raw).encode()),
    )


@pytest.fixture
def rig(monkeypatch, tmp_path):
    now = pilot.now_ms()
    feeds = []
    data = {}
    for raw in FIXTURES:
        kind = raw["kind"]
        data[kind] = raw | {"captured_ms": now}
        token_env = "CLEARWAY_SHADOW_TOKEN_" + kind.upper()
        monkeypatch.setenv(token_env, "private-token-" + kind)
        feeds.append(
            {
                "kind": kind,
                "source_id": raw["source_id"],
                "scope": raw["scope"],
                "authorization_ref": "mock-rights",
                "url": f"https://{HOST}/{kind}",
                "bearer_token_env": token_env,
                "poll_s": 5,
                "fresh_s": 10,
                "expires_ms": now + 120000,
            }
        )
    config = {
        "decision": "APPROVED_OBSERVATION_ONLY",
        "approval_ref": "mock-approval",
        "operator": "test-op",
        "reviewer": "test-review",
        "review_ref": "mock-review",
        "starts_ms": now - 60000,
        "ends_ms": now + 60000,
        "hosts": {HOST: PIN},
        "feeds": feeds,
    }
    path = tmp_path / "session.json"
    path.write_text(json.dumps(config))
    monkeypatch.setattr(settings, "SAFETY_MODE", "OBSERVE")
    monkeypatch.setenv("CLEARWAY_SHADOW_APPROVAL_FILE", str(path))
    key = secrets.token_hex(32)
    monkeypatch.setenv("CLEARWAY_SHADOW_OPERATOR_KEY", key)
    monkeypatch.setattr(
        shadow, "authority", dispatch_access.OperatorAccess("CLEARWAY_SHADOW_OPERATOR_KEY")
    )
    monkeypatch.setattr(shadow, "audit", deque(maxlen=256))
    handler = Mock(side_effect=lambda req: reply(data[req.url.path[1:]]))
    monkeypatch.setattr(shadow, "pilot", pilot.Pilot(httpx.MockTransport(handler)))
    with TestClient(app) as client:

        def signed(subpath, credential=key):
            route = BASE + subpath
            stamp, nonce = str(int(time.time())), secrets.token_hex(16)
            mac = dispatch_access.signature(
                credential, shadow.authority.boot, "GET", route, b"", stamp, nonce
            )
            return client.get(
                route,
                headers={
                    "X-Dispatch-Time": stamp,
                    "X-Dispatch-Nonce": nonce,
                    "X-Dispatch-Signature": mac,
                },
            )

        yield SimpleNamespace(
            client=client,
            signed=signed,
            handler=handler,
            data=data,
            config=config,
            path=path,
            key=key,
        )


def test_default_and_revoked_access_fail_closed(rig, monkeypatch):
    monkeypatch.delenv("CLEARWAY_SHADOW_APPROVAL_FILE")
    status = rig.client.get(BASE + "/status").json()
    assert status["pilot"] == "BLOCKED_EXTERNAL"
    assert all(p["status"] == "BLOCKED_EXTERNAL" for p in status["providers"].values())
    assert rig.signed("/camera/sample").status_code == 403
    rig.handler.assert_not_called()


def test_signed_reads_are_bounded_and_audit_is_minimal(rig, monkeypatch):
    assert rig.client.get(BASE + "/gps/sample").status_code == 401
    assert rig.client.get(BASE + "/audit").status_code == 401
    assert rig.client.get(BASE + "/gps/sample?mode=SIMULATION").status_code == 400
    assert rig.signed("/gps/sample", "different-key").status_code == 401
    status = rig.client.get(BASE + "/status").json()
    assert all(p["status"] == "UNCHECKED" for p in status["providers"].values())
    rig.handler.assert_not_called()
    for kind in rig.data:
        response = rig.signed(f"/{kind}/sample")
        assert response.json() == {"status": "MOCK", "sample": rig.data[kind]}
        assert response.headers["cache-control"] == "no-store"
        req = rig.handler.call_args.args[0]
        assert req.method == "GET" and req.url.host == PIN
        assert req.headers["host"] == req.extensions["sni_hostname"] == HOST
        assert req.headers["authorization"] == "Bearer private-token-" + kind
        assert not req.url.query and not req.content
    status = rig.client.get(BASE + "/status")
    assert "CONNECTED" not in status.text and status.json()["pilot"] == "BLOCKED_EXTERNAL"
    assert rig.signed("/gps/sample").status_code == 429
    assert rig.handler.call_count == 3
    log = rig.signed("/audit")
    events = log.json()["events"]
    assert any(e["result"] == "DENIED_401" for e in events)
    assert any(
        e["id"] == response.headers["x-request-id"] and e["result"] == "gps/MOCK" for e in events
    )
    for private in (
        "private-token",
        HOST,
        PIN,
        "session-alias",
        "test-edge",
        "progress_m",
        rig.key,
    ):
        assert private not in log.text + status.text
    monkeypatch.setattr(shadow, "RETENTION_S", 0)
    assert rig.signed("/audit").json()["events"] == []


@pytest.mark.parametrize(
    "case",
    [
        "expired",
        "future",
        "self-review",
        "no-rights",
        "wrong-host",
        "private-ip",
        "url-token",
        "no-token",
        "short-grant",
        "wrong-mode",
        "actuator-flag",
    ],
)
def test_approval_is_checked_before_any_read(rig, monkeypatch, case):
    config = rig.config
    grant = config["feeds"][0]
    if case == "expired":
        config["ends_ms"] = pilot.now_ms() - 1
    elif case == "future":
        config["starts_ms"] = pilot.now_ms() + 20000
    elif case == "self-review":
        config["reviewer"] = config["operator"].upper()
    elif case == "no-rights":
        config["feeds"].pop(0)
    elif case == "wrong-host":
        config["hosts"] = {}
    elif case == "private-ip":
        config["hosts"][HOST] = "127.0.0.1"
    elif case == "url-token":
        grant["url"] += "?key=private-token"
    elif case == "no-token":
        monkeypatch.delenv(grant["bearer_token_env"])
    elif case == "short-grant":
        grant["expires_ms"] = config["ends_ms"] - 1
    elif case == "wrong-mode":
        monkeypatch.setattr(settings, "SAFETY_MODE", "SIMULATION")
    else:
        monkeypatch.setattr(settings, "V2_REAL_ACTUATOR_ENABLED", True)
    rig.path.write_text(json.dumps(config))
    assert rig.signed("/camera/sample").status_code == 403
    assert rig.client.get(BASE + "/status").json()["pilot"] == "BLOCKED_EXTERNAL"
    rig.handler.assert_not_called()


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"captured_ms": 1700000000000}, "INVALID_TIME"),
        ({"captured_ms": 9999999999999}, "INVALID_TIME"),
        ({"scope": "another-vehicle"}, "SCOPE_MISMATCH"),
        ({"source_id": "another-source"}, "SCOPE_MISMATCH"),
        ({"lat": 0}, "INVALID_SAMPLE"),
        ({"speed_mps": -1}, "INVALID_SAMPLE"),
        ({"progress_m": "1"}, "INVALID_SAMPLE"),
        ({"edge": "x" * 9000}, "TOO_LARGE"),
    ],
)
def test_bad_sample_is_never_forwarded(rig, change, reason):
    rig.data["gps"].update(change)
    response = rig.signed("/gps/sample")
    assert response.status_code == 502 and response.json() == {"detail": reason}
    health = rig.client.get(BASE + "/status").json()["providers"]["gps"]
    assert health["status"] == "FAILED" and health["reason"] == reason


def test_mock_live_claim_health_expiry_and_credential_rotation(rig, monkeypatch):
    rig.data["phase"]["provenance"] = "LIVE"
    assert rig.signed("/phase/sample").json()["status"] == "MOCK"
    assert rig.signed("/camera/sample").status_code == 200
    monkeypatch.setenv("CLEARWAY_SHADOW_TOKEN_CAMERA", "rotated")
    later = pilot.now_ms() + 11000
    monkeypatch.setattr(pilot, "now_ms", lambda: later)
    health = rig.client.get(BASE + "/status").json()["providers"]
    assert health["phase"]["status"] == "STALE"
    assert health["camera"]["status"] == "UNCHECKED"


def test_revocation_during_fetch_discards_response(rig):
    def revoke(req):
        rig.path.unlink()
        return reply(rig.data["phase"])

    rig.handler.side_effect = revoke
    assert rig.signed("/phase/sample").json() == {"detail": "INVALID_APPROVAL"}
    assert rig.client.get(BASE + "/status").json()["pilot"] == "BLOCKED_EXTERNAL"


def test_live_payload_without_a_tls_connection_is_rejected(rig):
    config = pilot.approval()
    reader = pilot.AggregateReader(config, config.feeds[0], None)
    raw = rig.data["camera"] | {"provenance": "LIVE"}
    with pytest.raises(pilot.SourceError, match="UNVERIFIED_TRANSPORT"):
        reader.decode(reply(raw), [json.dumps(raw).encode()])


def test_operator_helper_uses_separate_key_and_instance(rig, monkeypatch, capsys):
    def local(request, timeout):
        if isinstance(request, str):
            assert request.endswith(BASE + "/status")
            response = rig.client.get(BASE + "/status")
        else:
            assert request.get_method() == "GET"
            response = rig.client.get(request.selector, headers=dict(request.header_items()))
        assert response.status_code == 200
        return io.BytesIO(response.content)

    monkeypatch.setattr(dispatch_request, "urlopen", local)
    monkeypatch.setattr(sys, "argv", ["dispatch_request", BASE + "/camera/sample"])
    dispatch_request.main()
    assert json.loads(capsys.readouterr().out)["status"] == "MOCK"
    monkeypatch.setattr(sys, "argv", ["dispatch_request", BASE + "/camera/sample", "--body", "-"])
    with pytest.raises(SystemExit):
        dispatch_request.main()
    assert rig.handler.call_count == 1


def test_redirect_is_not_followed(rig):
    rig.handler.side_effect = lambda req: httpx.Response(
        302, headers={"location": "https://other.example/"}
    )
    assert rig.signed("/phase/sample").json() == {"detail": "HTTP_REJECTED"}
    assert rig.handler.call_count == 1


def test_observe_cannot_invoke_simulator_or_publish(rig, monkeypatch):
    stop = Mock(side_effect=AssertionError("must not reach simulator"))
    monkeypatch.setattr(corridor.corridor_coordinator, "update_corridor", stop)
    monkeypatch.setattr(corridor.vms_manager, "evaluate_corridor", stop)
    monkeypatch.setattr(dispatch_runtime.vms_manager.network, "publish", stop)
    monkeypatch.setattr(dispatch_runtime.planner, "refresh", stop)
    assert rig.client.get("/api/v1/system/status").json()["mode"] == "OBSERVE"
    for route in ("plan", "safety/audit", "vms"):
        assert rig.client.get("/api/v1/corridor/" + route).status_code == 403
    for route in (
        "missions",
        "missions/test/telemetry",
        "corridor/preclearance/evaluate",
        "corridor/recovery/initiate",
        "simulations",
    ):
        assert rig.client.post("/api/v1/" + route, json={}).status_code == 403
    with pytest.raises(HTTPException) as exc:
        dispatch_runtime.refresh_plan(Mock())
    assert exc.value.status_code == 403
    assert rig.signed("/phase/sample").status_code == 200
    stop.assert_not_called()
