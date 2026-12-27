"""T98 fault injection on real signed routes, disposable storage and isolated signals."""

import json
import os
import secrets
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone

if sys.version_info >= (3, 11):
    from datetime import UTC
else:
    UTC = timezone.utc

import pytest

from apps.api.src import dispatch_access
from apps.api.src import dispatch_runtime as runtime
from apps.api.src.routers import arbitration
from controller.hardware.esp32_bridge import (
    ESP32HardwareBridge,
    HardwareBridgeConfig,
    SignalLEDColor,
)
from controller.mission.journal import MissionJournal
from controller.scheduler.inflow_gating import HOLD_S
from controller.scheduler.mission_arbitration import FLEET
from simulation.experiments.evaluate_watchdog import OUTPUT

API = "/api/v2/dispatch"
CREATE = API + "/console/missions"
DATA = {
    "mode": "SIMULATION",
    "vehicle_id": "AMB-115",
    "origin": {"lat": 10.776889, "lon": 106.700806},
    "scene": {"lat": 10.762622, "lon": 106.660172},
    "hospital": {"lat": 10.757766, "lon": 106.659632},
}
KEY = {"Idempotency-Key": "t98-create"}


def create(client):
    response = client.post(CREATE, headers=KEY, json=DATA)
    assert response.status_code == 201, response.text
    return response.json()


def command(snap):
    return {
        "mode": "SIMULATION",
        "revision": snap["revision"],
        "route_version": snap["plan"]["route_version"],
        "route_id": snap["plan"]["route_id"],
    }


def event(snap, seq=1, **kwargs):
    return {
        "route_version": snap["plan"]["route_version"],
        "route_id": snap["plan"]["route_id"],
        "transition_s": 7,
        "buffer_s": 2,
        "event_seq": seq,
        "ttl_s": 8,
        "source": "SUMO",
    } | kwargs


def test_restart_deduplicates_and_requires_fresh_evidence(operator_client):
    with operator_client() as client:
        snap = create(client)
        mid = snap["mission"]["mission_id"]
        url = f"{CREATE}/{mid}"
        plan = f"{API}/missions/{mid}/plan"
        old_boot = dispatch_access.access.boot
        body = event(snap, 7)
        old_sample = event(
            snap,
            8,
            side_queues={
                snap["plan"]["route_edges"][0]: {
                    "observed_at": time.time(),
                    "queued_vehicles": 0,
                    "storage_vehicles": 10,
                }
            },
        )
        assert client.post(plan, json=body).status_code == 200
        deadline = runtime.planner.plans[mid].valid_until
        assert client.post(plan, json=body).status_code == 200
        assert runtime.planner.plans[mid].valid_until == deadline
        assert client.post(plan, json=body | {"ttl_s": 10}).status_code == 409
        assert client.post(plan, json=event(snap, 8, issued_at=time.time() - 9)).status_code == 409
        moving = client.post(url + "/depart", json=command(snap)).json()
        assert moving["mission"]["status"] == "PASSING"
    with operator_client() as client:
        assert dispatch_access.access.boot != old_boot
        recovered = create(client)
        assert recovered["mission"]["mission_id"] == mid
        assert recovered["lock_until"] == snap["lock_until"]
        assert recovered["mission"]["current_gps"] is None
        assert recovered["mission"]["status"] == "PASSING"
        assert recovered["plan"]["event_seq"] == 7
        assert recovered["plan"]["watchdog"]["fault"] == "SERVER_RESTART"
        assert not runtime.planner.claims and not runtime.planner.handover_nodes
        assert client.post(plan, json=body).status_code == 409
        assert client.post(plan, json=old_sample).status_code == 409
        assert client.post(url + "/arrive", json=command(moving)).status_code == 409
        assert client.post(url + "/arrive", json=command(recovered)).status_code == 409
        fix = command(recovered) | {"node_id": "n_benthanh"}
        checked = client.post(url + "/check", json=fix).json()
        assert checked["plan"]["watchdog"]["fault"] is None
        assert client.post(plan, json=event(snap, 8)).status_code == 200
        arrived = client.post(url + "/arrive", json=command(checked)).json()
        assert arrived["mission"]["status"] == "ON_SCENE"
        assert client.post(url + "/arrive", json=command(checked)).status_code == 409
        assert len(client.get(API + "/missions").json()) == 1


def test_abrupt_exit_and_journal_integrity(operator_client):
    # Crash after a successful HTTP reply, without running lifespan shutdown.
    script = """
import os
from fastapi.testclient import TestClient
from apps.api.src.main import app
from apps.api.src import dispatch_access
import json, time, secrets
with TestClient(app) as c:
    body=json.dumps(DATA).encode()
    stamp,nonce=str(int(time.time())),secrets.token_hex(16)
    mac=dispatch_access.signature(os.environ['CLEARWAY_DEMO_OPERATOR_KEY'],
        dispatch_access.access.boot,'POST',CREATE,body,stamp,nonce,KEY['Idempotency-Key'])
    response=c.post(CREATE,content=body,headers=KEY | {'Content-Type':'application/json',
        'X-Dispatch-Time':stamp,'X-Dispatch-Nonce':nonce,'X-Dispatch-Signature':mac})
    response.raise_for_status()
    print(response.json()['mission']['mission_id'],flush=True)
    os._exit(17)
"""
    proc = subprocess.run(
        [sys.executable, "-c", f"{DATA=!r}\n{KEY=!r}\n{CREATE=!r}\n" + script],
        capture_output=True,
        timeout=60,
    )
    assert proc.returncode == 17, proc.stderr[-800:]
    with operator_client() as client:
        assert create(client)["mission"]["mission_id"].encode() in proc.stdout
    path = os.environ["CLEARWAY_DISPATCH_JOURNAL"]
    db = sqlite3.connect(path)
    with db:
        db.execute("UPDATE journal SET body = x'00'")
    db.close()
    with pytest.raises(ValueError, match="Damaged"), operator_client():
        pytest.fail("Unsafe startup")


def test_failed_write_rolls_back_then_retry(operator_client, monkeypatch):
    with operator_client() as client:

        def full(*args):
            raise sqlite3.OperationalError("disk full")

        with monkeypatch.context() as patch:
            patch.setattr(MissionJournal, "commit", full)
            assert client.post(CREATE, headers=KEY, json=DATA).status_code == 503
            assert client.get(API + "/missions").json() == []
        create(client)
        assert len(client.get(API + "/missions").json()) == 1


def test_gps_loss_duplicate_and_segment_recovery(operator_client):
    with operator_client() as client:
        snap = create(client)
        mid = snap["mission"]["mission_id"]
        route = runtime.reservation_manager.get_reservation(mid)
        node = runtime.hcmc_graph.nodes[runtime.hcmc_graph.edges[route.reserved_edges[1]].to_node]
        url = f"{API}/missions/{mid}"
        fix = {"lat": node.lat, "lon": node.lon, "observed_at": time.time()}
        first = client.post(url + "/gps", json=fix).json()
        assert client.post(url + "/gps", json=fix | {"speed_kmh": 50}).status_code == 409
        assert first["audit_trail"] == client.post(url + "/gps", json=fix).json()["audit_trail"]
        assert route.passed_edges and route.active_edges
        remaining = route.active_edges
        assert client.post(url + "/plan", json=event(snap)).status_code == 200
        lost = client.post(url + "/gps", json=DATA["origin"] | {"source": "GPS_UNAVAILABLE"}).json()
        assert lost["plan"]["watchdog"]["fault"] == "GPS_LOST"
        assert not runtime.planner.claims
    with operator_client():
        assert runtime.reservation_manager.get_reservation(mid).active_edges == remaining


@pytest.mark.parametrize(
    "kind,expected", [("REPLAY", "REPLAY"), ("VIDEO", "UNKNOWN"), ("SNAPSHOT", "OBSERVED")]
)
def test_camera_provenance_and_staleness(operator_client, monkeypatch, kind, expected):
    with operator_client() as client:
        snap = create(client)
        mid = snap["mission"]["mission_id"]
        eid = snap["plan"]["route_edges"][0]
        meta = {
            "source_type": kind,
            "mode": "AUTHORIZED_READ_ONLY",
            "congestion": {
                "freshness": "FRESH",
                "count": 0,
                "occupancy_proxy": 0,
                "queue_length_m": 0,
            },
            "traffic_observation": {
                "edge_id": eid,
                "quality": "USABLE",
                "captured_at": datetime.fromtimestamp(
                    time.time() - (20 if kind == "VIDEO" else 1), UTC
                ),
            },
        }
        monkeypatch.setattr(runtime, "camera_read", lambda _: meta)
        body = event(snap, edges={eid: {"camera_id": "test"}})
        result = client.post(f"{API}/missions/{mid}/plan", json=body).json()
        assert result["watchdog"]["cameras"]["test"] == expected
        if expected != "OBSERVED":
            assert result["watchdog"]["fault"] == "CAMERA_STALE"
        assert not result["readiness"]["handover"] and not runtime.planner.claims


def test_ws_disconnect_revokes_unexpired_event(operator_client):
    with operator_client() as client:
        snap = create(client)
        mid = snap["mission"]["mission_id"]
        path = "/ws/v2/dispatch/" + mid
        stamp, nonce = str(int(time.time())), secrets.token_hex(16)
        mac = dispatch_access.signature(
            os.environ["CLEARWAY_DEMO_OPERATOR_KEY"],
            dispatch_access.access.boot,
            "WS",
            path,
            b"",
            stamp,
            nonce,
        )
        url = f"{API}/missions/{mid}/plan"
        assert client.post(url, json=event(snap)).status_code == 200
        with client.websocket_connect(path) as ws:
            ws.send_json(
                {"x-dispatch-time": stamp, "x-dispatch-nonce": nonce, "x-dispatch-signature": mac}
            )
            assert ws.receive_json()["sequence"] == 1
        assert runtime.faults[mid] == "WS_DISCONNECTED"
        assert client.post(url, json=event(snap)).json()["watchdog"]["evidence"] == "UNKNOWN"
        assert client.post(url, json=event(snap, 2)).json()["watchdog"]["evidence"] == "SIMULATED"


@pytest.mark.parametrize(
    "exc,reason", [(TimeoutError, "MODEL_TIMEOUT"), (FileNotFoundError, "SOLVER_UNAVAILABLE")]
)
def test_failed_prediction_withdraws_grants(operator_client, monkeypatch, exc, reason):
    with operator_client() as client:
        snap = create(client)
        mid = snap["mission"]["mission_id"]
        url = f"{API}/missions/{mid}/plan"
        assert client.post(url, json=event(snap)).status_code == 200

        def fail(*a, **kw):
            raise exc()

        with monkeypatch.context() as patch:
            patch.setattr("controller.scheduler.dispatch_planner.forecast", fail)
            assert client.post(url, json=event(snap, 2)).status_code == 503
        assert client.get(url).json()["watchdog"]["fault"] == reason
        assert runtime.planner.plans[mid].valid_until == 0


def test_sumo_crash_consumes_approval(operator_client, monkeypatch):
    calls = []

    def crash(batch, approved=None):
        if approved:
            calls.append("started")
            raise subprocess.CalledProcessError(1, "sumo")
        return {"slots": [1], "as_of": time.time()}

    monkeypatch.setattr(arbitration, "exercise", crash)
    with operator_client() as client:
        data = {
            "mode": "SIMULATION",
            "max_wait_s": 60,
            "requests": [
                {"vehicle": v, "priority": 1, "approach": d, "expires_s": 90}
                for v, d in zip(FLEET, ("WEST", "SOUTH"), strict=False)
            ],
        }
        proposal = client.post(arbitration.BASE + "/review", json=data).json()
        approval = {"mode": "SIMULATION", "proposal_id": proposal["proposal_id"]}
        assert client.post(arbitration.BASE + "/approve", json=approval).status_code == 503
        assert client.post(arbitration.BASE + "/approve", json=approval).status_code == 409
        assert calls == ["started"]


def test_estop_latches_and_rejects_old_frames(operator_client):
    with operator_client() as client:
        url = "/api/v1/hardware"

        def send(cmd):
            return client.post(url + "/command", json={"command": cmd}).json()

        assert send("LAMP_TEST")["status"] == "OK"
        assert send("EMERGENCY_STOP")["mode"] == "EMERGENCY_STOP"
        try:
            assert send("LAMP_TEST")["status"] == "EMERGENCY_STOP"
            assert send("HEARTBEAT")["status"] == "EMERGENCY_STOP"
            state = client.get(url + "/telemetry").json()
            assert all(
                n["ew_color"] == n["ns_color"] == n["ped_color"] == "RED"
                and not n["emergency_strobe"]
                for n in state["nodes"].values()
            )
        finally:
            assert send("RESET_FAULTS")["status"] == "OK"
    bridge = ESP32HardwareBridge(HardwareBridgeConfig(stop_color=SignalLEDColor.OFF))
    bridge.connect()
    bridge.send_frame({"cmd": "EMERGENCY_STOP"})
    bridge.emulator.tick(time.monotonic() + 60)
    assert all(node.ew_color.value == "OFF" for node in bridge.emulator.nodes.values())
    assert "STALE_FRAME" in bridge.emulator.process_incoming_frame(
        '{"seq":2,"cmd":"RESET_FAULTS","timestamp_ms":0}'
    )


def test_measured_fallback():
    run = json.loads(OUTPUT.read_text())
    assert run["gate_end_s"] - run["gate_start_s"] == HOLD_S
    assert run["gate_start_s"] < run["fault_at_s"] < run["gate_end_s"]
    assert run["completed"] == 40 and run["collisions"] == 0
    assert run["measured"]["side_p95_wait_s"] <= 60 and run["measured"]["spillback_lane_s"] == 0
    assert set(run["faults"]) == {"TIMEOUT", "SOLVER_UNAVAILABLE"}


def test_restart_restores_bench_stop(operator_client):
    from apps.api.src.routers.hardware import hardware_bridge

    endpoint = "/api/v1/hardware/command"
    with operator_client() as client:
        client.post(endpoint, json={"command": "EMERGENCY_STOP"}).raise_for_status()
    hardware_bridge.connect()  # New emulator, like a fresh API process.
    with operator_client() as client:
        try:
            assert (
                client.post(endpoint, json={"command": "LAMP_TEST"}).json()["status"]
                == "EMERGENCY_STOP"
            )
        finally:
            assert client.post(endpoint, json={"command": "RESET_FAULTS"}).json()["status"] == "OK"


def test_watchdog_expires_without_reads(operator_client):
    with operator_client() as client:
        snap = create(client)
        mid = snap["mission"]["mission_id"]
        url = f"{API}/missions/{mid}/plan"
        assert client.post(url, json=event(snap)).status_code == 200
        state = runtime.planner.plans[mid]
        runtime.watchdog_tick(state.valid_until)
        assert not state.valid_until and runtime.faults[mid] == "EVENT_EXPIRED"
        assert client.post(url, json=event(snap)).json()["watchdog"]["evidence"] == "UNKNOWN"


def test_restart_preserves_closed_or_cancelled_state(operator_client):
    with operator_client() as client:
        snap = create(client)
        url = CREATE + "/" + snap["mission"]["mission_id"] + "/cancel"
        command_body = command(snap) | {"reason": "end exercise"}
        result = client.post(url, json=command_body).json()
        assert result["mission"]["status"] == "CANCELLED"
    with operator_client() as client:
        same = create(client)
        assert same["mission"]["status"] == "CANCELLED"
        assert same["revision"] == result["revision"] and same["lock_until"] is None
        assert client.post(url, json=command_body).status_code == 409


def test_expired_lock_never_renewed_on_restart(operator_client, monkeypatch):
    with operator_client() as client:
        snap = create(client)
    monkeypatch.setattr(time, "time", lambda: snap["lock_until"] + 1)
    with operator_client() as client:
        restored = create(client)
        assert restored["lock_until"] == snap["lock_until"]
        assert restored["plan"]["status"] == "Route reservation expired"
        assert not runtime.planner.claims and not runtime.planner.inflow_gate.owner
