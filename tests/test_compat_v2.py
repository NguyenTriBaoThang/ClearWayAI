"""T87. Real API records and legacy fixtures cross the same read-only boundary."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from apps.api.src.compat import CONTRACT, adapt
from apps.api.src.schemas import EmergencyMissionSchema, TelemetrySnapshotSchema

ROOT = Path(__file__).resolve().parents[1]
T = 1797100000
V1 = {"source": "test-t87", "source_mode": "DEMO_FIXTURE", "timestamp_s": T}


def legacy_rows():
    mission = EmergencyMissionSchema(
        mission_id="m",
        vehicle_id="v",
        vehicle_type="ambulance",
        target_facility="test",
        eta_hospital_min=1.5,
        status="ACTIVE",
        corridor_intersections=["node_a"],
    )
    frame = TelemetrySnapshotSchema(
        intersection_id="node_a",
        sim_time_sec=2.5,
        timestamp="2026-12-13T00:00:00Z",
        active_mission=mission,
    )
    plan = {"mission_id": "m", "corridor_status": "ACTIVE", "active_horizon_nodes": ["node_a"]}
    analytics = {"avg_speed_kmh": 36, "avg_queue_m": 0, "occupancy_pct": 72}
    board = {
        "board_id": "board",
        "node_id": "node_a",
        "mode": "NOMINAL",
        "message_line_1_vi": "Test",
    }
    return [
        adapt("Mission", mission.model_dump(), **V1),
        adapt("Route", mission.model_dump(), **V1),
        adapt("Observation", analytics, **V1),
        adapt("SignalPlan", plan, **V1),
        adapt("Readiness", plan, **V1),
        adapt("Advisory", board, **V1),
        adapt("Snapshot", frame.model_dump(mode="json")),
    ]


def test_units_and_legacy_uncertainty():
    mission, route, obs, plan, state, board, frame = legacy_rows()
    assert mission.eta_hospital_s == 90 and mission.scene is None
    assert route.intersection_ids == ["node_a"] and not route.edge_ids
    assert route.distance_m is None and route.eta_s is None
    assert obs.speed_mps == 10 and obs.queue_m == 0 and obs.occupancy_ratio == 0.72
    assert plan.route_version is None and state.state == "UNKNOWN"
    assert board.sequence is None and frame.sequence is None and frame.sim_time_s == 2.5
    assert frame.timestamp_s == 1797120000


@pytest.fixture
def dispatch(operator_client):
    with operator_client() as client:
        payload = {
            "mode": "SIMULATION",
            "vehicle_id": "AMB-115",
            "origin": {"lat": 10.776889, "lon": 106.700806},
            "scene": {"lat": 10.762622, "lon": 106.660172},
            "hospital": {"lat": 10.757766, "lon": 106.659632},
        }
        response = client.post(
            "/api/v2/dispatch/console/missions",
            json=payload,
            headers={"Idempotency-Key": "contract-test-87"},
        )
        assert response.status_code == 201, response.text
        route = client.post(
            "/api/v2/routing/route",
            json={
                "origin_lat": payload["origin"]["lat"],
                "origin_lon": payload["origin"]["lon"],
                "dest_lat": payload["hospital"]["lat"],
                "dest_lon": payload["hospital"]["lon"],
            },
        )
        assert route.status_code == 200, route.text
        return response.json(), route.json()


def test_dispatch_sequence_and_subscription(dispatch):
    data, route = dispatch
    mid = data["mission"]["mission_id"]
    packet = {"version": 1, "sequence": 1, "event": "snapshot", "data": data}
    assert adapt("Snapshot", packet, mission_id=mid).sequence == 1
    update = dict(packet, sequence=2, event="plan")
    assert adapt("Snapshot", update, previous_sequence=1, mission_id=mid).event == "plan"
    for changes in (
        {"sequence": 3},
        {"sequence": 1},
        {"event": "snapshot"},
        {"version": 2},
        {"data": dict(data, revision=99)},
        {"data": dict(data, mode="LIVE_CONNECTED")},
    ):
        with pytest.raises(ValueError):
            adapt("Snapshot", update | changes, previous_sequence=1, mission_id=mid)
    with pytest.raises(ValueError):
        adapt("Snapshot", packet, mission_id="other")
    path = adapt("Route", route, source_mode="SIMULATION")
    lon, lat = route["geojson"]["features"][0]["geometry"]["coordinates"][0]
    assert (path.geometry[0][0].lat, path.geometry[0][0].lon) == (lat, lon)
    route["geojson"]["features"][0]["geometry"]["coordinates"][0] = [lat, lon]
    with pytest.raises(ValueError):
        adapt("Route", route, source_mode="SIMULATION")


@pytest.mark.parametrize(
    "changes",
    [
        {"speed_kmh": -1},
        {"occupancy_proxy": 1.1},
        {"queue_length_m": float("nan")},
        {"mode": "LIVE_CONNECTED"},
        {"source_mode": "OFFLINE_VIDEO"},
        {"captured_at": "2026-12-13T03:00:00"},
        {"captured_at": None, "media_time_s": None},
        {"real_actuator_permitted": True},
    ],
)
def test_invalid_observation(changes):
    with pytest.raises(ValueError):
        adapt(
            "Observation",
            {"source_id": "synthetic", "mode": "DEMO_FIXTURE", "media_time_s": 1} | changes,
        )


def test_expired_records_are_not_usable():
    with pytest.raises(ValueError):
        adapt("Readiness", {"state": "READY", "valid_until": T}, **V1)
    with pytest.raises(ValueError):
        adapt(
            "Advisory",
            {
                "zone": "a",
                "message": "expired",
                "valid_from": T - 1,
                "expires_at": T,
                "sequence": 1,
            },
            source="DISPATCH_VMS",
            source_mode="SIMULATOR_MOCK",
            timestamp_s=T,
        )


def test_python_output_is_decoded_by_typescript(dispatch):
    node = shutil.which("node")
    if (
        not node
        or int(subprocess.check_output([node, "-p", "process.versions.node.split('.')[0]"])) < 22
    ):
        pytest.skip("Node 22.6+ required for the TypeScript consumer")
    data, route = dispatch
    mid = data["mission"]["mission_id"]
    rows = legacy_rows() + [
        adapt("Mission", data["mission"]),
        adapt("Route", route, source_mode="SIMULATION"),
        adapt("Observation", {"source_id": "synthetic", "mode": "DEMO_FIXTURE", "media_time_s": 1}),
        adapt("SignalPlan", data["plan"]),
        adapt("Readiness", data["plan"]["readiness"]),
        adapt(
            "Advisory",
            {
                "zone": "node_a",
                "message": "test",
                "valid_from": T - 1,
                "expires_at": T + 1,
                "sequence": 4,
            },
            source="DISPATCH_VMS",
            source_mode="SIMULATOR_MOCK",
            timestamp_s=T,
        ),
        adapt(
            "Snapshot",
            {"version": 1, "sequence": 1, "event": "snapshot", "data": data},
            mission_id=mid,
        ),
    ]
    records = [row.model_dump(mode="json") for row in rows]
    for row in records:
        assert CONTRACT.validate_python(row).model_dump(mode="json") == row
    assert rows[9].queue_m is None and rows[9].clock == "media"
    result = subprocess.run(
        [node, "--experimental-strip-types", "packages/shared/tests/compat.mjs"],
        cwd=ROOT,
        input=json.dumps(records),
        text=True,
        capture_output=True,
        timeout=45,
    )
    assert result.returncode == 0, result.stderr
