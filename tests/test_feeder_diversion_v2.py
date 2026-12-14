"""T95 branch queue, routing and measured diversion outcomes."""

import json
import shutil
import time
from dataclasses import replace

import pytest

from controller.routing.gis_router import HCMCRoadGraph, SoftRouteReservation
from controller.routing.traffic_route import EdgeTraffic
from controller.vms.feeder import COMPLIANCE, FeederStudy, blocked_edges, review
from controller.vms.network_advisory import AdvisoryPublisher
from simulation.experiments.evaluate_diversion import OUTPUT, evaluate

INCOMING = "e_3t2_1"
ROUTE = [INCOMING, "e_3t2_2", "e_ltk_1"]
FEEDER = "e_conn_caothang_hv_rev"
ALT = "e_hv_2"


@pytest.fixture
def branch():
    graph = HCMCRoadGraph()
    sample = {
        "observed_at": 100,
        "queued": 3,
        "stock": 5,
        "arrivals_upper": 4,
        "storage": 20,
        "exit_open": True,
        "emergency_access_clear": True,
    }
    study = FeederStudy(
        approach="e_hv_1",
        feeder=FEEDER,
        destination="n_choray",
        parallel=[ALT],
        loads={FEEDER: sample, ALT: sample},
        diversion_upper=4,
        oldest_wait_s=5,
        service_vps_lower=0.5,
    )

    def check(now=100, blocked=frozenset()):
        return review(
            graph.edges, graph.prohibited_turns, ROUTE, INCOMING, study, now, blocked=blocked
        )

    return graph, study, check


def test_fork_and_uptake_bounds(branch):
    graph, study, check = branch
    result = check()
    assert result["allowed"] and result["gate_safe"] and result["receiving"] == 11
    assert result["wait_upper_s"] == 25 and result["queue_upper"] == 7
    assert [r["diverted"] for r in result["scenarios"]] == [0, 1, 2, 3, 4]
    assert [r["parallel_remaining"] for r in result["scenarios"]] == [11, 10, 9, 8, 7]
    assert check(blocked={ALT})["reason"] == "ILLEGAL_PATH"
    lock = SoftRouteReservation(
        "mock", "r1", 1, ROUTE, 99, traffic={ALT: EdgeTraffic(observed_at=100, closed=True)}
    )
    assert blocked_edges(graph, lock, "r1", 100) == {ALT}
    assert not blocked_edges(graph, lock, "r2", 100)
    graph.prohibited_turns.add((study.approach, ALT))
    assert not check()["allowed"]
    graph.prohibited_turns.clear()
    study.parallel.append("e_ltk_2_rev")
    study.destination = "n_ltk_scene"
    assert check()["reason"] == "PROTECTED_OR_WRONG_EXIT"


@pytest.mark.parametrize(
    ("key", "field", "value", "reason"),
    [
        (ALT, "stock", 12, "PARALLEL_FULL"),
        (ALT, "exit_open", False, "ACCESS_UNVERIFIED"),
        (ALT, "emergency_access_clear", None, "ACCESS_UNVERIFIED"),
        (ALT, "observed_at", 90, "PARALLEL_UNKNOWN"),
        (ALT, "observed_at", 101, "PARALLEL_UNKNOWN"),
        (FEEDER, "stock", 16, "FEEDER_SPILLBACK"),
        (FEEDER, "emergency_access_clear", False, "ACCESS_UNVERIFIED"),
        (FEEDER, "observed_at", 90, "FEEDER_UNKNOWN"),
    ],
)
def test_capacity_and_evidence(branch, key, field, value, reason):
    _, study, check = branch
    setattr(study.loads[key], field, value)
    result = check()
    assert not result["allowed"] and result["reason"] == reason
    assert result["gate_safe"] == (key == ALT)


def test_never_assume_diversion_to_meet_max_wait(branch):
    _, study, check = branch
    study.oldest_wait_s = 39
    assert check()["expires_at"] == 101
    assert check(101)["reason"] == "MAX_WAIT" and not check(101)["gate_safe"]
    del study.loads[FEEDER]
    assert check()["queue_upper"] is None and not check()["allowed"]


def test_multilink_suppression_and_mission_lifecycle(branch):
    graph, study, check = branch
    graph._add_edge(replace(graph.edges[ALT], edge_id="tail", from_node="n_choray", to_node="sink"))
    study.parallel.append("tail")
    study.destination = "sink"
    assert check()["reason"] == "PARALLEL_UNKNOWN"
    study.loads["tail"] = study.loads[ALT].model_copy(update={"stock": 14})
    assert check()["reason"] == "PARALLEL_FULL"
    study.loads["tail"].stock = 5
    publisher = AdvisoryPublisher()
    plan = {
        "mission_id": "dispatch",
        "route_version": 1,
        "route_edges": ROUTE,
        "mode": "SIMULATION",
        "status": "TRACKING",
        "as_of": 100,
        "evidence_source": "SUMO",
        "inflow_gate": {"action": "NOMINAL"},
        "edges": [
            {
                "edge_id": INCOMING,
                "state": "MONITORING",
                "reservation": None,
                "advisory_window": {"signal_id": "node_b", "expires_at": 118},
                "downstream": {"to_edge": ROUTE[1]},
                "feeder_review": check(),
            }
        ],
    }

    def publish(state):
        publisher.publish(state, graph, {}, 120, {"node_b"})

    def read(now=100):
        return publisher.snapshot({"node_b"}, now, graph, None)["events"]

    publish(plan)
    assert read()[0]["alternative_link"]["edge_ids"] == [ALT, "tail"]
    conflict = plan | {"mission_id": "rescue", "route_edges": ["tail"], "edges": []}
    publish(conflict)
    assert read()[0]["alternative_link"] is None
    assert read()[0]["feeder_review"]["reason"] == "PRIORITY_ACCESS"
    publish(conflict | {"status": "CANCELLED"})
    assert read()[0]["alternative_link"]
    graph.edges["tail"].closed = True
    assert read()[0]["alternative_link"] is None
    graph.edges["tail"].closed = False
    publish(plan)
    assert read(110)[0]["alternative_link"] is None
    assert read(110)[0]["feeder_review"] is None
    publish(plan | {"route_version": 2, "as_of": 111, "edges": []})
    assert not read(111)
    publish(plan | {"status": "CANCELLED", "as_of": 112})
    assert not read(112)


def test_signed_feeder_replaces_legacy_hint_and_cancels(branch, operator_client, monkeypatch):
    graph, study, _ = branch
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now)
    for load in study.loads.values():
        load.observed_at = now
    base = "/api/v2/dispatch/missions"
    with operator_client() as client:
        mission = client.post(
            base,
            json={
                "origin": {"lat": 10.776889, "lon": 106.700806},
                "scene": {"lat": 10.762622, "lon": 106.660172},
            },
        ).json()
        mid = mission["mission_id"]
        url = f"{base}/{mid}"
        (x, y), (u, v) = graph.edges[INCOMING].geometry
        client.post(
            url + "/gps",
            json={"lat": y + 0.82 * (v - y), "lon": x + 0.82 * (u - x), "speed_kmh": 40},
        ).raise_for_status()
        plan = mission["plan"]
        event = {
            "route_id": plan["route_id"],
            "route_version": plan["route_version"],
            "source": "SUMO",
            "transition_s": 6,
            "buffer_s": 3,
            "edges": {
                INCOMING: {
                    "history": [{"timestamp": now, "queue_length_m": 25}],
                    "travel_time": {"observed_at": now, "seconds": 114, "uncertainty_s": 2},
                }
            },
            "advisory_alternatives": {
                INCOMING: {
                    "edge_id": "e_conn_caothang_hv",
                    "observed_at": now,
                    "queued_vehicles": 0,
                    "storage_vehicles": 50,
                    "arrivals_upper": 1,
                    "diversion_upper": 4,
                    "exit_open": True,
                }
            },
        }

        def send(seq):
            return client.post(
                url + "/plan",
                json=event | {"event_seq": seq, "feeder_studies": {INCOMING: study.model_dump()}},
            )

        def local():
            return [
                e
                for e in client.get("/api/v2/dispatch/advisories?zones=node_b").json()["events"]
                if e["mission_id"] == mid
            ]

        send(1).raise_for_status()
        assert local()[0]["alternative_link"]["edge_ids"] == [ALT]
        del study.loads[ALT]
        send(2).raise_for_status()
        assert (
            local()[0]["alternative_link"] is None
            and local()[0]["feeder_review"]["reason"] == "PARALLEL_UNKNOWN"
        )
        assert send(1).status_code == 409
        client.post(url + "/cancel", json={}).raise_for_status()
        assert not local()


def test_measured_network_and_side_impact():
    data = json.loads(OUTPUT.read_bytes())
    assert data["mode"] == "ISOLATED_SUMO" and data["source"] == "SUMO"
    assert len(data["runs"]) == 15
    for seed in (95, 96, 97):
        group = [r for r in data["runs"] if r["seed"] == seed]
        assert tuple(r["compliance_pct"] for r in group) == COMPLIANCE
        assert len({r["demand_sha256"] for r in group}) == 1
        for diverted, row in enumerate(group):
            assert row["finished"] == 40 and row["diverted"] == diverted
            assert row["decision"]["committed"]["defer_turn_s"] == row["gate_s"] == 6
            assert row["network_delay_vehicle_s"] > row["ev_delay_s"] > 0
            assert row["feeder_queue"]["peak"] > 0 and row["feeder_queue"]["vehicle_s"] > 0
            assert row["parallel_queue"]["vehicle_s"] >= 0


def test_sumo_same_departures():
    if not all(shutil.which(cmd) for cmd in ("sumo", "netconvert")):
        pytest.skip("Requires SUMO and netconvert")
    runs = evaluate(seeds=(95,), levels=(0, 100))["runs"]
    assert [r["diverted"] for r in runs] == [0, 4]
    assert all(r["finished"] == 40 for r in runs)
    assert runs[0]["demand_sha256"] == runs[1]["demand_sha256"]
