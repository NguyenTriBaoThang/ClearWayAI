"""Zone-specific VMS snapshots derived from a local, gateway-reviewed dispatch lease."""

import pytest

from controller.routing.gis_router import HCMCRoadGraph
from controller.vms.network_advisory import AlternativeObservation, citizen_snapshot, demo_snapshot
from controller.vms.vms_manager import VMSManager

EDGE, NEXT, ALT = "e_3t2_1", "e_3t2_2", "e_conn_caothang_hv"


@pytest.fixture
def feed():
    manager = VMSManager()
    graph = HCMCRoadGraph()
    plan = {
        "mission_id": "disp-example",
        "as_of": 100,
        "status": "TRACKING",
        "route_version": 1,
        "route_edges": [EDGE, NEXT],
        "mode": "SIMULATION",
        "evidence_source": "SUMO",
        "inflow_gate": {"action": "NOMINAL"},
        "edges": [
            {
                "edge_id": EDGE,
                "state": "ACTIVE",
                "reservation": {"signal_id": "node_b", "expires_at": 108},
                "downstream": {"to_edge": NEXT},
            }
        ],
        "vehicle_id": "PRIVATE",
        "scene": {"lat": 1, "lon": 2},
        "actor": "PRIVATE",
    }
    alternative = AlternativeObservation(
        edge_id=ALT,
        observed_at=98,
        storage_vehicles=40,
        queued_vehicles=5,
        arrivals_upper=3,
        diversion_upper=4,
        exit_open=True,
    )

    def publish():
        manager.network.publish(plan, graph, {EDGE: alternative}, 109, manager.gantries)

    def read(zone="node_b", now=100):
        return manager.network.snapshot({zone}, now, graph, None)

    return graph, plan, alternative, publish, read


def test_citizen_projection_excludes_dispatch_identity_and_private_fields(feed):
    _, plan, _, publish, read = feed
    publish()
    packet = read()
    original = packet["events"][0]
    original.update(scene=plan["scene"], patient="PRIVATE", message="PRIVATE")
    original["alternative_link"]["origin"] = plan["scene"]
    public = citizen_snapshot(packet)
    event = public["events"][0]
    assert "PRIVATE" not in str(public) and "lat" not in str(public)
    assert plan["mission_id"] not in str(public)
    assert event["mission_id"] == citizen_snapshot(packet)["events"][0]["mission_id"]
    assert event["route_version"] == original["route_version"]
    assert event["sequence"] == original["sequence"]
    assert event["alternative_link"]["edge_id"] == ALT
    assert citizen_snapshot(read(now=108))["events"] == []


def test_citizen_demo_obeys_closures_and_cannot_publish(feed, operator_client):
    graph, *_ = feed
    packet = demo_snapshot(graph, 101)
    item = packet["events"][0]
    assert item["expires_at"] == 131 and item["alternative_link"]["expires_at"] == 111
    graph.edges[ALT].closed = True
    assert demo_snapshot(graph, 102)["events"][0]["alternative_link"] is None
    url = "/api/v2/dispatch/advisories/citizen"
    with operator_client() as client:
        assert client.get(url + "?zone=all").status_code == 422
        assert client.get(url + "?zone=node_a&demo=true").status_code == 422
        assert client.post(url + "?zone=node_b").status_code == 405
        demo = client.get(url + "?zone=node_b&demo=true")
        assert demo.headers["cache-control"] == "no-store"
        assert demo.json()["source"] == "CITIZEN_DEMO"
        assert client.get(url + "?zone=node_b").json()["events"] == []
        assert client.get("/api/v2/dispatch/advisories?zones=node_b").json()["events"] == []


def test_zone_scoping_idempotence_privacy_expiry_and_resubscription(feed):
    _, plan, _, publish, read = feed
    publish()
    first = read()
    (event,) = first["events"]
    assert event["alternative_link"]["edge_id"] == ALT
    assert event.keys() == {
        "mission_id",
        "route_version",
        "zone",
        "from_edge",
        "to_edge",
        "gated_turn",
        "severity",
        "expires_at",
        "alternative_link",
        "message",
        "valid_from",
        "sequence",
    }
    assert "PRIVATE" not in str(first) and not read("node_a")["events"]
    plan["as_of"] = 101
    publish()
    assert read(now=101)["events"] == first["events"]
    expired = read(now=108)
    assert expired["events"] == [] and expired["revision"] > first["revision"]
    plan["as_of"] = 110
    publish()
    assert read(now=110)["revision"] == expired["revision"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("queued_vehicles", 33),
        ("diversion_upper", 35),
        ("observed_at", 90),
        ("observed_at", 101),
        ("exit_open", False),
        ("edge_id", "e_thd_1"),
        ("edge_id", "e_3t2_1_rev"),
        ("edge_id", NEXT),
    ],
)
def test_unverified_overloaded_or_disconnected_alternative_withheld(feed, field, value):
    _, _, alt, publish, read = feed
    setattr(alt, field, value)
    publish()
    (event,) = read()["events"]
    assert event["alternative_link"] is None and event["severity"] == "WARNING"


def test_alternative_can_expire_or_close_before_the_main_advisory(feed):
    graph, plan, alt, publish, read = feed
    alt.observed_at = 94
    publish()
    assert read(now=103.9)["events"][0]["alternative_link"]
    assert read(now=104)["events"][0]["alternative_link"] is None
    plan["as_of"] = 105
    alt.observed_at = 105
    publish()
    graph.edges[ALT].closed = True
    assert read(now=106)["events"][0]["alternative_link"] is None
    graph.edges[ALT].closed = False
    graph.prohibited_turns.add((EDGE, ALT))
    publish()
    assert read(now=106)["events"][0]["alternative_link"] is None


def test_concurrent_diversions_do_not_share_a_single_capacity_estimate(feed):
    _, plan, _, publish, read = feed
    publish()
    plan["mission_id"] = "disp-second"
    publish()
    assert len(read()["events"]) == 2
    assert all(e["alternative_link"] is None for e in read()["events"])
    plan["status"] = "CANCELLED"
    publish()
    (survivor,) = read()["events"]
    assert survivor["alternative_link"]["edge_id"] == ALT


def test_keep_scene_access_open_during_dwell_and_release_on_cancel(feed):
    _, plan, _, publish, read = feed
    plan["scene_zone"] = {"protected_edges": [ALT]}
    publish()
    assert read()["events"][0]["alternative_link"] is None
    plan["status"] = "ON_SCENE"
    publish()
    assert not read()["events"]
    plan.update(mission_id="disp-second", status="TRACKING", scene_zone={})
    publish()
    assert read()["events"][0]["alternative_link"] is None
    plan.update(mission_id="disp-example", status="CANCELLED")
    publish()
    assert read()["events"][0]["alternative_link"]["edge_id"] == ALT
