"""T72 tests use the actual T64 topology, T71 forecasts and simulated mission GPS."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from ai.clearance.dispatch_prediction import PLAN
from controller.mission.dispatch_mission import (
    DispatchConflictError,
    DispatchMissionManagerV2,
    GeoCoordinate,
)
from controller.routing.gis_router import HCMCRoadGraph
from controller.safety.signal_safety_gateway import SignalColor
from controller.scheduler.dispatch_planner import DispatchPlanner, PlanEvent
from controller.scheduler.inflow_gating import PROGRAM

ORIGIN = GeoCoordinate(10.776889, 106.700806)
DEST = GeoCoordinate(10.757766, 106.659632)
EDGE = "e_ntmk_1"


def readiness_event(plan, now, seq):
    roi = {
        "start": 0,
        "end": 1,
        "visibility": "CLEAR",
        "confidence": 0.9,
        "obstruction_clear": True,
        "occupancy": 0.1,
        "queue_m": 0,
    }
    return evidence(
        plan,
        now,
        seq,
        edges={},
        readiness={
            EDGE: {
                "observed_at": now,
                "regions": [roi],
                "phase": {
                    "signal_id": "node_a",
                    "program_id": PROGRAM,
                    "protected_green": True,
                    "from_edge": "edge_west_to_a",
                    "to_edge": "edge_a_to_b",
                    "conflicts_red": True,
                    "pedestrian_clear": True,
                    "valid_until": now + 5,
                },
            },
            "e_3t2_1": {
                "observed_at": now,
                "regions": [roi],
                "terminal_stop_before_junction": True,
                "terminal_free_m": 8,
            },
        },
    )


def test_watchdog_conflicting_green_and_all_red(scene, operator_client):
    from apps.api.src.dispatch_runtime import planner

    _, _, scheduler, now = scene
    target = scheduler.graph.nodes[scheduler.graph.edges["e_3t2_1"].to_node]
    with operator_client() as client:
        base = "/api/v2/dispatch/missions"
        m = client.post(
            base,
            json={
                "origin": ORIGIN.to_dict(),
                "scene": {"lat": target.lat, "lon": target.lon},
            },
        ).json()
        body = readiness_event(m["plan"], now, 1).model_dump()
        body["inflow_gate"] = {
            "program_id": PROGRAM,
            "observed_at": now,
            "service_start_at": now,
            "phase": "WEST_ALL_RED",
            "all_red_elapsed_s": 3,
            "oldest_wait_s": 2,
            "arrivals_upper": 1,
            "service_vps_lower": 0.5,
            "pedestrian_clear": True,
            "other_priority_clear": True,
            "alternate_access_open": True,
            "egress_open": True,
        }
        result = client.post(f"{base}/{m['mission_id']}/plan", json=body).json()
        assert result["watchdog"]["fault"] == "SENSOR_INCONSISTENCY"
        assert result["readiness"]["handover"] is None
        assert not planner.claims and not planner.handover_nodes


def test_readiness_handover_arrival_expiry_and_cancel_via_api(scene, monkeypatch, operator_client):
    import time

    _, _, planner, start = scene
    node = planner.graph.nodes[planner.graph.edges["e_3t2_1"].to_node]
    now = start
    monkeypatch.setattr(time, "time", lambda: now)
    with operator_client() as client:
        mission = client.post(
            "/api/v2/dispatch/missions",
            json={
                "vehicle_id": "AMB-339",
                "origin": ORIGIN.to_dict(),
                "scene": {"lat": node.lat, "lon": node.lon},
            },
        ).json()
        mid = mission["mission_id"]
        url = f"/api/v2/dispatch/missions/{mid}"
        endpoint = f"/api/v2/corridor/readiness/{mid}"
        plan = mission["plan"]
        assert plan["route_edges"] == [EDGE, "e_3t2_1"]
        assert client.get(endpoint).json()["state"] == "UNKNOWN"

        def send(seq):
            body = readiness_event(plan, now, seq).model_dump()
            result = client.post(url + "/plan", json=body)
            result.raise_for_status()
            return result.json()["readiness"]

        assert send(1)["state"] == "PREPARING"
        assert client.get(endpoint).json()["segments"][0]["observations"] == 1
        now += 1
        ready = send(2)
        assert ready["state"] == "READY"
        assert ready["handover"] == {"action": "OPERATOR_REVIEW", "valid_until": now + 5}
        now += 1
        client.post(url + "/gps", json=position(planner.graph, 0.99)).raise_for_status()
        arrival = client.get(endpoint).json()
        assert arrival["state"] == "PREPARING" and arrival["handover"] is None
        assert arrival["segments"][0]["arrival_recheck_at"] == now
        assert send(3)["state"] == "PREPARING"
        now += 1
        assert send(4)["state"] == "READY"
        now += 5
        expired = client.get(endpoint).json()
        assert expired["state"] == "PARTIAL" and expired["handover"] is None
        assert send(5)["state"] == "PREPARING"
        now += 1
        assert send(6)["state"] == "READY"
        client.post(url + "/cancel", json={}).raise_for_status()
        released = client.get(endpoint).json()
        assert released["state"] == "RELEASED" and released["handover"] is None


@pytest.mark.parametrize(
    ("fault", "expected"),
    [
        ("occlusion", "PARTIAL"),
        ("blind_spot", "PARTIAL"),
        ("low_confidence", "PARTIAL"),
        ("queue", "NOT_READY"),
        ("occupancy", "NOT_READY"),
        ("obstacle", "BLOCKED"),
        ("expired", "UNKNOWN"),
        ("wrong_phase", "PARTIAL"),
        ("conflict", "NOT_READY"),
        ("absent", "UNKNOWN"),
        ("no_ev_capacity", "PARTIAL"),
        ("blocked_exit", "BLOCKED"),
    ],
)
def test_readiness_revokes_segment_on_incomplete_or_unsafe_evidence(scene, fault, expected):
    _, mission, planner, now = scene
    plan = planner.refresh(mission, None, now)
    for seq in (1, 2):
        event = readiness_event(plan, now, seq)
        result = planner.refresh(mission, None, now, event)["readiness"]
        now += 1
    # Longer default mission has unobserved edges beyond the protected turn.
    assert result["state"] == "PARTIAL" and result["segments"][0]["state"] == "READY"
    event = readiness_event(plan, now, 3)
    sample = event.readiness[EDGE]
    roi = sample.regions[0]
    if fault == "occlusion":
        roi.visibility = "OCCLUDED"
    elif fault == "blind_spot":
        roi.end = 0.9
    elif fault == "low_confidence":
        roi.confidence = 0.79
    elif fault == "queue":
        roi.queue_m = 3
    elif fault == "occupancy":
        roi.occupancy = 0.3
    elif fault == "obstacle":
        roi.obstruction_clear = False
    elif fault == "expired":
        sample.observed_at = now - 10
    elif fault == "wrong_phase":
        sample.phase.to_edge = "edge_a_to_na"
    elif fault == "conflict":
        sample.phase.conflicts_red = False
    elif fault == "absent":
        del event.readiness[EDGE]
    elif fault == "blocked_exit":
        event.downstream[EDGE].exit_open = False
    else:
        event.downstream[EDGE].turn_batch["edge_a_to_b_0"].pop("emergency_ambulance")
    revoked = planner.refresh(mission, None, now, event)["readiness"]
    assert revoked["segments"][0]["state"] == expected
    assert revoked["handover"] is None
    new = readiness_event(plan, now + 1, 4)
    assert (
        planner.refresh(mission, None, now + 1, new)["readiness"]["segments"][0]["state"]
        == "PREPARING"
    )


def test_readiness_cannot_promote_camera_snapshot_or_missing_camera(scene):
    from datetime import datetime, timezone

    _, mission, planner, now = scene
    plan = planner.refresh(mission, None, now)
    event = readiness_event(plan, now, 1).model_dump()
    event["edges"] = {EDGE: {"camera_id": "fixture-camera"}}
    reading = {
        "traffic_observation": {
            "quality": "USABLE",
            "edge_id": EDGE,
            "captured_at": datetime.fromtimestamp(now, timezone.utc),
        },
        "congestion": {"freshness": "FRESH", "occupancy_proxy": 0, "queue_length_m": 0},
    }
    result = planner.refresh(
        mission, None, now, PlanEvent.model_validate(event), lambda _: reading
    )["readiness"]
    assert result["segments"][0]["reason"] == "CAMERA_SNAPSHOT_ONLY"
    lost = planner.refresh(mission, None, now + 1, camera_read=lambda _: None)["readiness"]
    assert lost["segments"][0]["state"] == "UNKNOWN" and lost["handover"] is None


def test_readiness_requires_distinct_storage_and_resets_across_unobserved_expiry(scene):
    _, mission, planner, now = scene
    plan = planner.refresh(mission, None, now)

    def row(event, clock):
        return planner.refresh(mission, None, clock, event)["readiness"]["segments"][0]

    assert row(readiness_event(plan, now, 1), now)["observations"] == 1
    event = readiness_event(plan, now + 1, 2)
    event.downstream[EDGE].observed_at = now
    assert row(event, now + 1)["observations"] == 1
    current = readiness_event(plan, now + 2, 3)
    assert row(current, now + 2)["state"] == "READY"
    repeated = current.model_copy(deep=True)
    repeated.event_seq = 4
    repeated.readiness[EDGE].phase.valid_until += 3
    assert row(repeated, now + 3)["valid_until"] == now + 7
    assert row(readiness_event(plan, now + 8, 5), now + 8)["observations"] == 1


def test_readiness_roi_continuity_and_aggregate():
    from controller.scheduler.corridor_readiness import Region, aggregate, region_status

    fields = {
        "visibility": "CLEAR",
        "confidence": 0.8,
        "queue_m": 0,
        "occupancy": 0.2,
        "obstruction_clear": True,
    }
    spans = [Region(start=0.4, end=1, **fields), Region(start=0, end=0.4, **fields)]
    assert region_status(spans) is None
    spans[1].end = 0.39
    assert region_status(spans) == ("PARTIAL", "COVERAGE_GAP")
    assert aggregate([]) == "UNKNOWN"
    assert aggregate(["RELEASED", "READY"]) == "READY"
    assert aggregate(["READY", "UNKNOWN"]) == "PARTIAL"
    assert aggregate(["UNKNOWN", "BLOCKED"]) == "BLOCKED"


def edge_row(plan, eid=EDGE):
    return next(row for row in plan["edges"] if row["edge_id"] == eid)


def position(graph, fraction):
    points = graph.edges[EDGE].geometry
    (ax, ay), (bx, by) = points[0], points[-1]
    return {"lat": ay + fraction * (by - ay), "lon": ax + fraction * (bx - ax), "speed_kmh": 40}


def evidence(plan, now, seq=1, **overrides):
    lanes = {
        f"edge_a_to_b_{i}": {
            "stock": {"car": 2},
            "queued": {"car": 1},
            "arrivals_upper": {"car": 1},
            "previous_departures": {"car": 1},
            "entry_free_m": 200,
        }
        for i in range(3)
    }
    return PlanEvent.model_validate(
        {
            "route_id": plan["route_id"],
            "route_version": plan["route_version"],
            "event_seq": seq,
            "source": "SUMO",
            "transition_s": 6,
            "buffer_s": 3,
            "ttl_s": 8,
            "edges": {
                EDGE: {
                    "plan_id": PLAN,
                    "history": [{"timestamp": now, "queue_length_m": 25}],
                    "travel_time": {"observed_at": now, "seconds": 114, "uncertainty_s": 2},
                }
            },
            "side_queues": {
                EDGE: {"observed_at": now, "queued_vehicles": 1, "storage_vehicles": 10}
            },
            "downstream": {
                EDGE: {
                    "to_edge": "e_3t2_1",
                    "profile": "SUMO_SPILLBACK_SINGLE_FILE_V1",
                    "observed_at": now,
                    "window_s": 60,
                    "coverage": "FULL",
                    "exit_open": True,
                    "lanes": lanes,
                    "turn_batch": {
                        k: ({"car": 4, "emergency_ambulance": 1} if k.endswith("_0") else {})
                        for k in lanes
                    },
                }
            },
        }
        | overrides
    )


@pytest.fixture
def scene(monkeypatch):
    # Keep event retries and expiry boundaries independent of workstation speed.
    import time

    start = time.time()
    monkeypatch.setattr(time, "time", lambda: start)
    graph = HCMCRoadGraph()
    manager = DispatchMissionManagerV2()
    mission, _ = manager.create_mission("AMB-339", ORIGIN, DEST)
    scheduler = DispatchPlanner(graph)
    return manager, mission, scheduler, start


def test_dispatch_registers_route_and_priority_neighborhood_before_evidence(scene):
    _, mission, scheduler, now = scene
    initial = scheduler.refresh(mission, None, now)
    edges = initial["edges"]
    assert set(initial["route_edges"]) == {r["edge_id"] for r in edges if "route" in r["roles"]}
    assert {"SCENE_ZONE", "FEEDER_DOWNSTREAM", "ROUTE"} <= {r["monitor_priority"] for r in edges}
    assert edges[0]["monitor_priority"] == "SCENE_ZONE"
    assert all(r["state"] == "MONITORING" and r["reservation"] is None for r in edges)
    far = scheduler.refresh(mission, None, now, evidence(initial, now))
    assert edge_row(far)["reason"] == "OUTSIDE_LOCAL_WINDOW" and not scheduler.claims
    optimistic = evidence(initial, now, 2)
    optimistic.edges[EDGE].travel_time.seconds = 20
    row = edge_row(scheduler.refresh(mission, None, now, optimistic))
    assert row["distance_to_junction_m"] > scheduler.config.horizon_distance_m
    assert row["reason"] == "OUTSIDE_LOCAL_WINDOW"
    assert not far["real_actuator_permitted"]


def test_gateway_reviews_window_without_altering_phase(scene):
    _, _, scheduler, _ = scene
    gateway = scheduler.gateway
    colors = dict.fromkeys(("eb", "wb", "sb", "nb"), SignalColor.RED)
    colors["eb"] = SignalColor.GREEN
    assert gateway.review_advisory_window(colors, 5, 10) == "ADVISORY_WINDOW_ACCEPTED"
    assert gateway.review_advisory_window(colors, 5, 9) == "SERVICE_BELOW_MIN_GREEN"
    assert gateway.review_advisory_window(colors, 5, 76) == "SERVICE_EXCEEDS_MAX_GREEN"
    assert gateway.review_advisory_window(colors, float("nan"), 15) == "INVALID_WINDOW_DURATION"
    colors["nb"] = SignalColor.GREEN
    assert gateway.review_advisory_window(colors, 5, 10) == "MOVEMENT_CONFLICT"


def test_downstream_storage_revokes_reservation_and_bounds_its_expiry(scene):
    manager, mission, scheduler, now = scene
    initial = scheduler.refresh(mission, None, now)
    manager.update_gps(mission.mission_id, **position(scheduler.graph, 0.82))
    event = evidence(initial, now)
    event.downstream[EDGE].observed_at = now - 7
    row = edge_row(scheduler.refresh(mission, None, now, event))
    assert row["state"] == "ACTIVE" and row["reservation"]["expires_at"] == now + 3
    assert edge_row(scheduler.refresh(mission, None, now + 3))["state"] == "MONITORING"
    event = evidence(initial, now, seq=2)
    for lane in event.downstream[EDGE].lanes.values():
        lane.entry_free_m = 0
    row = edge_row(scheduler.refresh(mission, None, now + 4, event))
    assert (
        row["downstream"]["receiving_car_equivalents"] == 0
        and row["reason"] == "NO_RECEIVING_SPACE"
    )
    assert not scheduler.claims
    legacy = evidence(initial, now, seq=3, downstream={})
    row = edge_row(scheduler.refresh(mission, None, now + 4, legacy))
    assert row["reason"] == "NO_DOWNSTREAM_SENSOR" and row["reservation"] is None
    short = evidence(initial, now, seq=4)
    short.downstream[EDGE].window_s = 8
    assert (
        edge_row(scheduler.refresh(mission, None, now + 4, short))["reason"]
        == "STORAGE_HORIZON_TOO_SHORT"
    )
    wrong = evidence(initial, now, seq=5)
    wrong.downstream[EDGE].to_edge = EDGE
    with pytest.raises(DispatchConflictError):
        scheduler.refresh(mission, None, now + 4, wrong)


def test_rolling_window_retracts_on_later_eta_and_releases_after_passage(scene):
    manager, mission, scheduler, now = scene
    initial = scheduler.refresh(mission, None, now)
    event = evidence(initial, now)
    scheduler.refresh(mission, None, now, event)

    def move(fraction):
        manager.update_gps(mission.mission_id, **position(scheduler.graph, fraction))
        return edge_row(scheduler.refresh(mission, None, now))

    preparing = move(0.75)
    assert preparing["state"] == "PREPARE" and preparing["deadline_at"] > now
    due = move(0.82)
    assert due["state"] == "ACTIVE" and due["deadline_at"] <= now
    assert due["safety_review"] == "ADVISORY_WINDOW_ACCEPTED"
    assert 0 < due["expected_benefit_s"] <= 12 and due["confidence"] == "QUEUE_ONLY"
    slow = evidence(initial, now, 2)
    slow.edges[EDGE].travel_time.seconds = 600
    later = edge_row(scheduler.refresh(mission, None, now, slow))
    assert later["eta_lower_s"] is not None and later["state"] == "MONITORING"
    assert later["reservation"] is None and not scheduler.claims
    assert move(1)["state"] == "RELEASE"
    assert move(0.82)["reason"] == "VEHICLE_PASSED" and not scheduler.claims


def test_duplicate_timeout_and_stale_event_never_rearm_a_lease(scene):
    manager, mission, scheduler, now = scene
    initial = scheduler.refresh(mission, None, now)
    manager.update_gps(mission.mission_id, **position(scheduler.graph, 0.82))
    first = evidence(initial, now, ttl_s=3)
    lease = edge_row(scheduler.refresh(mission, None, now, first))["reservation"]
    assert lease["expires_at"] == now + 3
    retry = scheduler.refresh(mission, None, now + 1, first)
    assert edge_row(retry)["reservation"] == lease
    with pytest.raises(DispatchConflictError):
        scheduler.refresh(mission, None, now + 2, evidence(initial, now, ttl_s=20))
    assert edge_row(scheduler.refresh(mission, None, now + 3, first))["reason"] == "EVENT_EXPIRED"
    assert not scheduler.claims
    renewed = scheduler.refresh(mission, None, now + 4, evidence(initial, now + 4, 2))
    assert edge_row(renewed)["reservation"]["event_seq"] == 2
    with pytest.raises(DispatchConflictError):
        scheduler.refresh(mission, None, now + 4, first)
    expired = scheduler.refresh(mission, None, mission.expires_at)
    assert expired["status"] == "MISSION_EXPIRED"
    assert all(r["state"] == "RELEASE" for r in expired["edges"]) and not scheduler.claims


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("high", "SIDE_QUEUE_PRESSURE"),
        ("absent", "SIDE_QUEUE_UNKNOWN"),
        ("stale", "SIDE_QUEUE_UNKNOWN"),
        ("transition", "TRANSITION_TOO_SHORT"),
        ("uncertain", "ETA_WINDOW_TOO_WIDE"),
        ("unobserved", "QUEUE_UNKNOWN"),
    ],
)
def test_local_evidence_and_gateway_gates(scene, case, reason):
    manager, mission, scheduler, now = scene
    initial = scheduler.refresh(mission, None, now)
    manager.update_gps(mission.mission_id, **position(scheduler.graph, 0.82))
    event = evidence(initial, now)
    if case == "high":
        event.side_queues[EDGE].queued_vehicles = 5
    elif case == "absent":
        event.side_queues = {}
    elif case == "stale":
        event.side_queues[EDGE].observed_at = now - 10
    elif case == "transition":
        event.transition_s = 4
    elif case == "uncertain":
        event.edges[EDGE].travel_time.uncertainty_s = 400
    else:
        event.edges[EDGE].history[-1].queue_length_m = None
    row = edge_row(scheduler.refresh(mission, None, now, event))
    assert row["state"] == "MONITORING" and row["reason"] == reason
    assert row["reservation"] is None


def test_concurrent_ready_evidence_never_grants_both_handovers(scene):
    manager, _, scheduler, now = scene
    node = scheduler.graph.nodes[scheduler.graph.edges["e_3t2_1"].to_node]
    target = GeoCoordinate(node.lat, node.lon)
    missions = [manager.create_mission(key, ORIGIN, target)[0] for key in ("AMB-115", "AMB-339")]
    barrier = Barrier(2)

    def attempt(mission):
        plan = scheduler.refresh(mission, None, now)
        scheduler.refresh(mission, None, now, readiness_event(plan, now, 1))
        barrier.wait(timeout=10)
        return scheduler.refresh(mission, None, now + 1, readiness_event(plan, now + 1, 2))[
            "readiness"
        ]

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, missions))
    winner = next(r for r in results if r["state"] == "READY")
    loser = next(r for r in results if r["state"] == "BLOCKED")
    assert loser["reason"] == "MISSION_CONFLICT" and loser["handover"] is None
    assert all(r["state"] != "READY" for r in loser["segments"])
    scheduler.refresh(manager.cancel_mission(winner["mission_id"]), None, now + 2)
    other = manager.get_mission(loser["mission_id"])
    assert scheduler.refresh(other, None, now + 2)["readiness"]["state"] == "READY"
    scheduler.refresh(other, None, other.expires_at)
    assert not scheduler.handover_nodes


def test_contending_missions_can_only_hold_one_lease_and_cancel_releases_it(scene):
    manager, first, scheduler, now = scene
    second, _ = manager.create_mission("AMB-115", ORIGIN, DEST)
    barrier = Barrier(2)

    def submit(mission):
        plan = scheduler.refresh(mission, None, now)
        manager.update_gps(mission.mission_id, **position(scheduler.graph, 0.82))
        barrier.wait(timeout=10)
        return scheduler.refresh(mission, None, now, evidence(plan, now))

    with ThreadPoolExecutor(max_workers=2) as pool:
        plans = list(pool.map(submit, (first, second)))
    assert sorted(edge_row(p)["state"] for p in plans) == ["ACTIVE", "MONITORING"]
    owner = scheduler.claims["node_a"]["mission_id"]
    other = second if owner == first.mission_id else first
    cancelled = scheduler.refresh(manager.cancel_mission(owner), None, now)
    assert all(r["state"] == "RELEASE" for r in cancelled["edges"])
    assert edge_row(scheduler.refresh(other, None, now))["state"] == "ACTIVE"


def test_api_registration_gps_reroute_duplicate_and_cancel(scene, operator_client):
    _, _, scheduler, now = scene
    with operator_client() as client:
        base = "/api/v2/dispatch/missions"
        create = {"vehicle_id": "AMB-339", "origin": ORIGIN.to_dict(), "scene": DEST.to_dict()}
        headers = {"Idempotency-Key": f"rolling-{now}"}
        first = client.post(base, json=create, headers=headers).json()
        mid = first["mission_id"]
        url = f"{base}/{mid}"
        assert first["plan"]["route_edges"] and first["plan"]["event_seq"] is None
        assert client.post(base, json=create, headers=headers).json()["mission_id"] == mid
        reroute = {
            "mission_id": mid,
            "current_lat": ORIGIN.lat,
            "current_lon": ORIGIN.lon,
            "dest_lat": DEST.lat,
            "dest_lon": DEST.lon,
        }
        route_api = "/api/v2/routing/reroute"
        assert client.post(route_api, json=reroute).json()["action"] == "INITIAL_PLAN"
        initial = client.get(url + "/plan").json()
        body = evidence(initial, now).model_dump()
        first_edge = edge_row(client.post(url + "/plan", json=body).json())
        assert first_edge["state"] == "MONITORING"
        near = client.post(url + "/gps", json=position(scheduler.graph, 0.82)).json()["plan"]
        assert edge_row(near)["state"] == "ACTIVE"
        feed = "/api/v2/dispatch/advisories?zones=node_a"
        advertised = client.get(feed).json()
        assert any(
            e["mission_id"] == mid and e["route_version"] == initial["route_version"]
            for e in advertised["events"]
        )
        assert (
            edge_row(client.post(url + "/plan", json=body).json())["reservation"]
            == edge_row(near)["reservation"]
        )
        node = scheduler.graph.nodes["n_hungvuong_nguyentriphuong"]
        off = reroute | {
            "current_lat": node.lat,
            "current_lon": node.lon,
            "operator_confirmed": True,
        }
        client.post(route_api, json=off).raise_for_status()
        result = client.post(route_api, json=off).json()
        assert result["action"] == "REROUTED_AND_RELEASED"
        rerouted = client.get(url + "/plan").json()
        assert rerouted["route_edges"] == result["route"]["edge_ids"]
        assert rerouted["previous_route"]["route_id"] == initial["route_id"]
        assert rerouted["previous_route"]["state"] == "RELEASE"
        assert all(e["mission_id"] != mid for e in client.get(feed).json()["events"])
        assert not any(r["reservation"] for r in rerouted["edges"])
        assert client.post(url + "/plan", json=body).status_code == 409
        cancelled = client.post(url + "/cancel", json={}).json()["plan"]
        assert cancelled["status"] == "CANCELLED"
        assert all(r["state"] == "RELEASE" for r in client.get(url + "/plan").json()["edges"])
        assert client.post(route_api, json=off).status_code == 409


def test_expired_route_requires_confirmation_and_stage_two_registers_new_leg(
    scene, operator_client
):
    from apps.api.src.dispatch_runtime import reservation_manager

    _, _, _, now = scene
    with operator_client() as client:
        base = "/api/v2/dispatch/missions"
        scene_point = {"lat": 10.762622, "lon": 106.660172}
        mission = client.post(
            base,
            json={"origin": ORIGIN.to_dict(), "scene": scene_point, "hospital": DEST.to_dict()},
        ).json()
        mid = mission["mission_id"]
        url = f"{base}/{mid}"
        routing = "/api/v2/routing/reroute"
        route_body = {
            "mission_id": mid,
            "current_lat": ORIGIN.lat,
            "current_lon": ORIGIN.lon,
            "dest_lat": scene_point["lat"],
            "dest_lon": scene_point["lon"],
        }
        client.post(routing, json=route_body).raise_for_status()
        res = reservation_manager.get_reservation(mid)
        res.ttl_sec = 0
        released = client.get(url + "/plan").json()
        assert all(r["state"] == "RELEASE" for r in released["edges"])
        assert (
            client.post(routing, json=route_body).json()["action"]
            == "AWAITING_OPERATOR_CONFIRMATION"
        )
        renewed = client.post(routing, json=route_body | {"operator_confirmed": True}).json()
        assert renewed["route"]["route_version"] == 2
        for status in ("PLANNED", "PREPARING", "READY", "PASSING", "ON_SCENE"):
            if status == "ON_SCENE":
                client.post(url + "/gps", json=scene_point).raise_for_status()
            client.post(url + "/transition", json={"target_status": status}).raise_for_status()
        assert reservation_manager.get_reservation(mid) is None
        second = client.post(
            url + "/confirm-patient-pickup", json={"operator_id": "dispatcher"}
        ).json()["plan"]
        assert second["leg"] == "SCENE_TO_HOSPITAL" and second["route_version"] == 2
        assert second["previous_route"]["state"] == "RELEASE" and second["route_edges"]
        route_body.update(
            current_lat=scene_point["lat"],
            current_lon=scene_point["lon"],
            dest_lat=DEST.lat,
            dest_lon=DEST.lon,
        )
        assert client.post(routing, json=route_body).json()["route"]["route_version"] == 2


def test_api_advisory_replaces_overloaded_link_and_rejects_older_evidence(scene, operator_client):
    _, _, scheduler, now = scene
    with operator_client() as client:
        base = "/api/v2/dispatch/missions"
        mission = client.post(
            base, json={"origin": ORIGIN.to_dict(), "scene": DEST.to_dict()}
        ).json()
        mid = mission["mission_id"]
        url = f"{base}/{mid}"
        edge = "e_3t2_1"
        geometry = scheduler.graph.edges[edge].geometry
        (ax, ay), (bx, by) = geometry[0], geometry[-1]
        client.post(
            url + "/gps",
            json={"lon": ax + 0.82 * (bx - ax), "lat": ay + 0.82 * (by - ay), "speed_kmh": 40},
        ).raise_for_status()
        body = evidence(mission["plan"], now).model_dump()
        for f in ("edges", "side_queues", "downstream"):
            body[f][edge] = body[f].pop(EDGE)
        sample = body["downstream"][edge]
        sample["to_edge"] = "e_3t2_2"
        for f in ("lanes", "turn_batch"):
            sample[f] = {k.replace("edge_a_to_b", "edge_b_to_c"): v for k, v in sample[f].items()}
        alternative = {
            "edge_id": "e_conn_caothang_hv",
            "observed_at": now,
            "queued_vehicles": 5,
            "storage_vehicles": 40,
            "arrivals_upper": 3,
            "diversion_upper": 4,
            "exit_open": True,
        }
        body["advisory_alternatives"] = {edge: alternative}
        response = client.post(url + "/plan", json=body)
        response.raise_for_status()
        row = edge_row(response.json(), edge)
        assert row["reservation"] is None and row["advisory_window"]["signal_id"] == "node_b"
        feed = "/api/v2/dispatch/advisories?zones=node_b"

        def local():
            return next(e for e in client.get(feed).json()["events"] if e["mission_id"] == mid)

        assert local()["alternative_link"]["edge_id"] == "e_conn_caothang_hv"
        new_body = body | {
            "event_seq": 2,
            "advisory_alternatives": {edge: alternative | {"queued_vehicles": 36}},
        }
        client.post(url + "/plan", json=new_body).raise_for_status()
        assert local()["alternative_link"] is None
        assert client.post(url + "/plan", json=body).status_code == 409
        assert local()["alternative_link"] is None
        assert client.get("/api/v2/dispatch/advisories?zones=node_z").status_code == 422
        client.post(url + "/cancel", json={}).raise_for_status()


@pytest.mark.parametrize("fault", ["cancel", "stream", "gps", "console_cancel", "scene_exit"])
def test_api_gate_is_released_and_auditable_after_fault(scene, operator_client, fault, monkeypatch):
    from apps.api.src.dispatch_runtime import planner
    from controller.scheduler.inflow_gating import InflowGate

    monkeypatch.setattr(planner, "inflow_gate", InflowGate(planner.gateway))
    _, _, scheduler, now = scene
    with operator_client() as client:
        base = "/api/v2/dispatch/missions"
        if fault == "scene_exit":
            mission = client.post(
                base,
                json={
                    "origin": {"lat": 10.7648, "lon": 106.6885},
                    "scene": ORIGIN.to_dict(),
                    "hospital": DEST.to_dict(),
                },
            ).json()
            url = f"{base}/{mission['mission_id']}"
            client.post(url + "/gps", json=ORIGIN.to_dict()).raise_for_status()
            for stage in ("PLANNED", "READY", "PASSING", "ON_SCENE"):
                client.post(url + "/transition", json={"target_status": stage}).raise_for_status()
            mission = client.post(
                url + "/confirm-patient-pickup", json={"operator_id": "op"}
            ).json()
            assert EDGE in mission["plan"]["scene_zone"]["egress"]
        else:
            mission = client.post(
                base, json={"origin": ORIGIN.to_dict(), "scene": DEST.to_dict()}
            ).json()
        url = f"{base}/{mission['mission_id']}"
        client.post(url + "/gps", json=position(scheduler.graph, 0.82)).raise_for_status()
        body = evidence(mission["plan"], now).model_dump()
        storage = body["downstream"][EDGE]
        onward = storage | {"to_edge": "e_3t2_2"}
        for field in ("lanes", "turn_batch"):
            onward[field] = {
                k.replace("edge_a_to_b", "edge_b_to_c"): v for k, v in storage[field].items()
            }
        body["downstream"]["e_3t2_1"] = onward
        body["inflow_gate"] = {
            "program_id": PROGRAM,
            "observed_at": now,
            "service_start_at": now,
            "phase": "WEST_ALL_RED",
            "all_red_elapsed_s": 3,
            "oldest_wait_s": 2,
            "arrivals_upper": 1,
            "service_vps_lower": 0.5,
            "pedestrian_clear": True,
            "other_priority_clear": True,
            "alternate_access_open": True,
            "egress_open": True,
        }
        accepted = client.post(url + "/plan", json=body).json()["inflow_gate"]
        if fault == "scene_exit":
            assert accepted["reason"] == "SCENE_ACCESS_PROTECTED"
            assert planner.inflow_gate.owner is None
            client.post(url + "/cancel", json={}).raise_for_status()
            return
        assert accepted["action"] == "DEFER_TURN" and accepted["ends_at"] == now + 6
        feed = "/api/v2/dispatch/advisories?zones=node_a"
        publication = client.get(feed)
        assert publication.headers["cache-control"] == "no-store"
        public = next(
            e for e in publication.json()["events"] if e["mission_id"] == mission["mission_id"]
        )
        assert public["gated_turn"] == {
            "from_sumo_edge": accepted["from_edge"],
            "to_sumo_edge": accepted["to_edge"],
            "expires_at": now + 6,
        }
        assert client.get(url + "/plan").json()["inflow_gate"] == accepted
        assert client.get(feed).json() == publication.json()
        if fault == "stream":
            body["edges"]["e_3t2_1"] = {"camera_id": "unavailable-test-camera"}
            body["event_seq"] += 1
            release = client.post(url + "/plan", json=body).json()["inflow_gate"]
            assert release["reason"] == "STREAM_LOST"
        elif fault == "gps":
            data = position(scheduler.graph, 0.82) | {"source": "GPS_UNAVAILABLE"}
            release = client.post(url + "/gps", json=data).json()["plan"]["inflow_gate"]
            assert release["reason"] == "GPS_LOST"
        elif fault == "console_cancel":
            console = "/api/v2/dispatch/console/missions/" + mission["mission_id"]
            snapshot = client.get(console).json()
            result = client.post(
                console + "/cancel",
                json={
                    "mode": "SIMULATION",
                    "reason": "End exercise",
                    "revision": snapshot["revision"],
                    "route_version": snapshot["plan"]["route_version"],
                    "route_id": snapshot["plan"]["route_id"],
                },
            ).json()
            release = result["plan"]["inflow_gate"]
            assert release["reason"] == "CANCELLED"
            assert planner.inflow_gate.owner is None
            assert not any(
                e["mission_id"] == mission["mission_id"] for e in client.get(feed).json()["events"]
            )
            assert all(e["state"] == "RELEASE" for e in result["plan"]["edges"])
        else:
            release = client.post(url + "/cancel", json={}).json()["plan"]["inflow_gate"]
            assert release["reason"] == "CANCELLED"
        assert release["action"] == "RELEASE"
        assert client.get(url + "/plan").json()["gate_history"][:2] == [accepted, release]
        if fault not in {"cancel", "console_cancel"}:
            client.post(url + "/cancel", json={}).raise_for_status()
        assert client.post(url + "/plan", json=body).status_code == 409
        assert all(
            e["mission_id"] != mission["mission_id"] for e in client.get(feed).json()["events"]
        )
