"""T78 fault injection against the operator boundary and isolated signal engine."""

import os
import random
import secrets
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from apps.api.src import dispatch_access
from apps.api.src.config import settings
from apps.api.src.main import app
from controller.routing.corridor_graph import SUMO_NETWORK
from controller.safety.signal_safety_gateway import GatewayTripReason, SignalSafetyGateway
from simulation.traci.manager import SCENARIOS_DIR, SyntheticCorridorEngine


def test_signed_command_freshness_atomic_replay_rate_and_restart(operator_client, monkeypatch):
    url = "/api/v2/dispatch/missions"
    body = (
        b'{"origin":{"lat":10.776889,"lon":106.700806},"scene":{"lat":10.762622,"lon":106.660172}}'
    )
    key = os.environ["CLEARWAY_DEMO_OPERATOR_KEY"]
    with TestClient(app) as client:
        boot = client.get("/api/v2/dispatch/security/context").json()["instance_id"]

        def headers(age=0):
            stamp, nonce = str(int(time.time()) - age), secrets.token_hex(16)
            return {
                "Content-Type": "application/json",
                "X-Dispatch-Time": stamp,
                "X-Dispatch-Nonce": nonce,
                "X-Dispatch-Signature": dispatch_access.signature(
                    key, boot, "POST", url, body, stamp, nonce
                ),
            }

        def post(h):
            return client.post(url, content=body, headers=h).status_code

        assert post({"Content-Type": "application/json"}) == 401
        assert post(headers(30)) == 401
        assert post(headers(-5)) == 401
        assert client.post(url, content=body + b" ", headers=headers()).status_code == 401
        identical = headers()
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(
                pool.map(
                    lambda h: client.post(url, content=body, headers=h), [identical, identical]
                )
            )
        assert sorted(r.status_code for r in replies) == [201, 409]
        mid = next(r.json()["mission_id"] for r in replies if r.status_code == 201)
        monkeypatch.setattr(dispatch_access.access, "limit", 1)
        assert post(headers()) == 429
        with operator_client() as signed:
            assert signed.post(f"{url}/{mid}/cancel", json={}).json()["status"] == "CANCELLED"
        pending = headers()
        monkeypatch.setattr(dispatch_access, "access", dispatch_access.OperatorAccess())
        assert post(pending) == 401
        monkeypatch.delenv("CLEARWAY_DEMO_OPERATOR_KEY")
        assert post(headers()) == 503


@pytest.mark.parametrize("mode", ["OBSERVE", "REPLAY", "AUTHORIZED_PILOT", "unknown"])
def test_reader_modes_cannot_command_with_operator_credentials(mode, operator_client, monkeypatch):
    monkeypatch.setattr(settings, "SAFETY_MODE", mode)
    with operator_client() as client:
        with client.websocket_connect("/ws/telemetry") as stream:
            stream.send_json({"action": "step"})
            assert stream.receive_json()["event"] == "error"
        assert client.get("/api/v1/hardware/status").status_code == 200
        assert (
            client.post("/api/v1/hardware/command", json={"command": "HEARTBEAT"}).status_code
            == 403
        )
        assert (
            client.post("/api/v1/hardware/sync", json={"nodes": {}, "emergency": False}).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/simulations", json={"name": "safety", "scenario_id": "fixture"}
            ).status_code
            == 403
        )
        point = {"lat": 10.776889, "lon": 106.700806}
        assert (
            client.post(
                "/api/v2/dispatch/missions",
                json={"origin": point, "scene": point, "mode": "SIMULATION"},
            ).status_code
            == 403
        )


def test_gateway_random_commands_and_watchdog_preserve_clearance():
    rng = random.Random(78)
    gateway = SignalSafetyGateway.for_simulation_network(SUMO_NETWORK)
    node = "node_a"
    cfg = gateway.node_configs[node]
    phase, started = gateway.start_phase, 0
    trips = set()
    for tick in range(1, 1201):
        clock = tick * 0.5
        result = gateway.verify_and_sanitize_command(
            node, rng.randrange(-1, 7), clock, heartbeat=tick % 24 < 10
        )
        if result.intervention:
            trips.add(result.intervention.trip_reason)
        assert gateway.check_conflict_free(result.current_approach_colors)
        if result.sanitized_phase == phase:
            if phase in (0, 3):
                assert clock - started < cfg.max_green_sec
            continue
        if phase in (0, 3):
            assert result.sanitized_phase == phase + 1 and clock - started >= cfg.min_green_sec
        elif phase in (1, 4):
            assert result.sanitized_phase == phase + 1 and clock - started >= cfg.min_yellow_sec
        else:
            assert result.sanitized_phase in (0, 3) and clock - started >= cfg.min_all_red_sec
        phase, started = result.sanitized_phase, clock
    assert GatewayTripReason.HEARTBEAT_TIMEOUT in trips
    with pytest.raises(ValueError):
        gateway.verify_and_sanitize_command(node, 0, clock - 1)


def test_simulation_uses_each_nodes_own_phase_program(tmp_path):
    document = ET.parse(SUMO_NETWORK)
    document.find("tlLogic[@id='node_b']/phase").set("duration", "25")
    document.find("tlLogic[@id='node_b']").findall("phase")[1].set("duration", "7")
    network = tmp_path / "timing.net.xml"
    document.write(network)
    gateway = SignalSafetyGateway.for_simulation_network(network)
    assert gateway.get_nominal_phase(30, "node_a") == 0
    assert gateway.get_nominal_phase(30, "node_b") == 1
    for clock, proposed, expected in [(2, 0, 0), (25, 1, 1), (30, 3, 1), (32, 3, 2), (34, 3, 3)]:
        assert (
            gateway.verify_and_sanitize_command("node_b", proposed, clock).sanitized_phase
            == expected
        )


def test_simulator_withdraws_override_and_restarts_in_clearance():
    engine = SyntheticCorridorEngine(SCENARIOS_DIR / "corridor_peak_emergency.rou.xml")
    assert set(engine.phases.values()) == {5}
    for _ in range(72):
        engine.override_phase = 0
        engine.step(0.5)
    assert engine.phases["node_c"] == 0
    for _ in range(6):
        engine.step(0.5)
    assert engine.override_phase is None
    assert engine.phases["node_c"] == 1
    for _ in range(8):
        engine.step(0.5)
    assert engine.phases["node_c"] == 2
    for _ in range(4):
        engine.step(0.5)
    assert engine.phases["node_c"] == 3
    restarted = SyntheticCorridorEngine(SCENARIOS_DIR / "corridor_peak_emergency.rou.xml")
    assert restarted.override_phase is None and set(restarted.phases.values()) == {5}


def test_link_recovery_keeps_unpassed_reservations_and_requires_arrival(operator_client):
    from apps.api.src.dispatch_runtime import hcmc_graph, reservation_manager

    origin = {"lat": 10.776889, "lon": 106.700806}
    target = {"lat": 10.757766, "lon": 106.659632}
    with operator_client() as client:
        mission = client.post(
            "/api/v2/dispatch/missions", json={"origin": origin, "scene": target}
        ).json()
        mid = mission["mission_id"]
        url = f"/api/v2/dispatch/missions/{mid}"
        client.post(
            "/api/v2/routing/reroute",
            json={
                "mission_id": mid,
                "current_lat": origin["lat"],
                "current_lon": origin["lon"],
                "dest_lat": target["lat"],
                "dest_lon": target["lon"],
            },
        ).raise_for_status()
        route = reservation_manager.get_reservation(mid)
        path = route.reserved_edges.copy()
        for status in ("PLANNED", "READY", "PASSING"):
            client.post(
                url + "/transition", json={"target_status": status, "actor": "fake-role"}
            ).raise_for_status()
        end = hcmc_graph.nodes[hcmc_graph.edges[path[0]].to_node]
        plan = client.post(url + "/gps", json={"lat": end.lat, "lon": end.lon}).json()["plan"]
        assert plan["link_recovery"]["passed_edges"] == [path[0]]
        assert route.active_edges == path[1:] and route.reserved_edges == path
        assert (
            client.post(url + "/transition", json={"target_status": "RECOVERY"}).status_code == 409
        )
        assert reservation_manager.get_reservation(mid).active_edges == path[1:]
        mission = client.get(url).json()
        assert all(
            e["actor"] == "demo-operator"
            for e in mission["audit_trail"]
            if e["event_type"] == "STATUS_TRANSITION"
        )
        audit = client.get("/api/v2/dispatch/security/audit").json()["events"]
        assert any(e["mission_id"] == mid and e["decision"] == "authorized" for e in audit)
        client.post(url + "/cancel", json={}).raise_for_status()
        assert reservation_manager.get_reservation(mid) is None
