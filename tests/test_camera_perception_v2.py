import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from ai.calibration.camera_roi import ROIProfile, load_profile
from ai.detection.camera_perception import (
    CLASSES,
    CameraPerception,
    ModelUnavailable,
    TrafficObservation,
)
from ai.detection.yolo_detector import Detection
from apps.api.src.camera_ingestion import CameraStream, SourceInfo
from apps.api.src.camera_providers import Frame, SourceError
from apps.api.src.main import app
from data.cameras.generate_fixture import replay_bytes

SOURCE = "clearway-road-replay"
START = datetime(2026, 1, 1, tzinfo=timezone.utc)


@pytest.fixture
def day():
    clip = replay_bytes().split(b"\n", 1)[1]
    return Image.frombytes("L", (64, 32), clip[6:2054]).convert("RGB")


def sample(kind, t=0):
    captured = START + timedelta(seconds=t) if t is not None and kind != "REPLAY" else None
    return TrafficObservation(
        source_id=SOURCE,
        source_type=kind,
        mode="DEMO_FIXTURE",
        captured_at=captured,
        ingested_at=START,
        roi_version=1,
        media_time_s=t if kind == "REPLAY" else None,
    )


def box(label, x=8, y=7, w=8, h=4):
    return Detection((x / 64, y / 32, (x + w) / 64, (y + h) / 32), 0.8, 0, label)


def test_dense_snapshot_counts_union_and_static_mask(day):
    p = load_profile(SOURCE)
    detections = [box(name) for name in CLASSES] + [
        box("car", 16, 13, 3, 4),
        box("car", 8, 22),
        box("person"),
    ]
    observer = CameraPerception(lambda _: detections)
    for t in (0, 0.1, 100):
        out = observer.process(sample("SNAPSHOT", t), day, p)
        assert out.counts == dict.fromkeys(CLASSES, 1)
        assert len(out.boxes) == 4 and out.mean_confidence == pytest.approx(0.8)
        assert out.occupancy_proxy == pytest.approx(32 / (64 * 14 - 4 * 2))
        assert out.temporal_status == "SINGLE_IMAGE" and out.trajectories is None
        assert out.wait_s is out.speed_kmh is out.queue_length_m is out.flow_vph is None
    assert observer.tracker.frame_count == 0


def test_empty_day_and_unavailable_model(day):
    profile = load_profile(SOURCE)
    result = CameraPerception(lambda _: []).process(sample("SNAPSHOT"), day, profile)
    assert result.counts == dict.fromkeys(CLASSES, 0) and result.occupancy_proxy == 0
    assert result.mean_confidence is None and result.model_dump()["metric_availability"]["counts"]

    def unavailable(_):
        raise ModelUnavailable("MODEL_UNAVAILABLE")

    failed = CameraPerception(unavailable).process(sample("SNAPSHOT"), day, profile)
    assert failed.quality == "UNKNOWN" and failed.counts is failed.occupancy_proxy is None
    assert failed.quality_flags == ["MODEL_UNAVAILABLE"]


@pytest.mark.parametrize(
    ("color", "conditions", "reason"),
    [
        (8, (), "DARK"),
        (128, (), "LOW_VISIBILITY"),
        (None, ("RAIN",), "RAIN"),
        (None, ("OCCLUDED",), "OCCLUDED"),
    ],
)
def test_quality_gates_run_before_inference(day, color, conditions, reason):
    image = day if color is None else Image.new("RGB", day.size, (color,) * 3)
    observer = CameraPerception(lambda _: pytest.fail("inference on unusable frame"))
    out = observer.process(sample("VIDEO"), image, load_profile(SOURCE), conditions)
    assert reason in out.quality_flags and out.quality == "UNKNOWN"
    assert not any(out.model_dump()["metric_availability"].values())


def survey():
    data = load_profile(SOURCE).model_dump()
    points = [(0, 0), (63, 0), (63, 31), (0, 31), (14, 8), (33, 12)]
    pairs = [(p, tuple(c / 2 for c in p)) for p in points]
    data["survey"] = {
        "reference": "analytical grid",
        "max_error_m": 0.01,
        "fit": pairs[:4],
        "checks": pairs[4:],
    }
    return ROIProfile.model_validate(data)


@pytest.mark.parametrize("kind", ["VIDEO", "REPLAY"])
def test_timed_sequence_requires_continuity_and_metric_calibration(day, kind):
    observer = CameraPerception(lambda _: [box("car")])
    profile = load_profile(SOURCE)
    first = observer.process(sample(kind), day, profile)
    assert first.trajectories is None
    second = observer.process(sample(kind, 0.1), day, profile)
    assert len(second.trajectories[0].points) == 2
    assert second.speed_kmh is second.queue_length_m is None
    assert observer.process(sample(kind, 2), day, profile).trajectories is None
    assert observer.process(sample(kind, 1), day, profile).trajectories is None
    assert observer.process(sample(kind, None), day, profile).temporal_status == "MISSING_TIMESTAMP"
    metric = survey()
    for i in range(6):
        out = observer.process(sample(kind, i / 10), day, metric)
    assert out.speed_kmh == pytest.approx(0)
    assert 13 < out.queue_length_m < 15 and out.temporal_status == "TRACKING"


def test_moving_vehicle_has_metric_speed_but_no_stopped_queue(day):
    x = 5
    pipeline = CameraPerception(lambda _: [box("truck", x)])
    profile = survey()
    for i in range(6):
        x = 5 + i
        out = pipeline.process(sample("VIDEO", i / 10), day, profile)
    assert out.speed_kmh == pytest.approx(18, rel=0.03) and out.queue_length_m == 0


def test_stale_cached_and_invalid_observations_do_not_repeat_values(day):
    class Feed:
        broken = False

        def read(self, etag):
            if self.broken:
                raise SourceError("INVALID_IMAGE")
            return Frame(day, datetime.now(timezone.utc))

    feed = Feed()
    info = SourceInfo(SOURCE, "fixture", "REPLAY", "PROJECT_FIXTURE", "T65", True)
    stream = CameraStream(info, feed, threading.BoundedSemaphore(1), 1, 1, 10)
    stream.perception = CameraPerception(lambda _: [box("bus")])
    assert stream.observe(True)[0]["traffic_observation"]["boxes"][0]["label"] == "bus"
    assert stream.observe(False)[0]["traffic_observation"]["boxes"] is None
    stream.capture -= timedelta(seconds=60)
    stale = stream.observe(True)[0]["traffic_observation"]
    assert stale["counts"] is None and "STALE" in stale["quality_flags"]
    stream.next_read = 0
    feed.broken = True
    invalid = stream.observe()[0]["traffic_observation"]
    assert "INVALID_IMAGE" in invalid["quality_flags"] and invalid["boxes"] is None


def test_schema_and_camera_rights():
    path = Path(__file__).resolve().parents[1] / "packages/shared/schemas/TrafficObservation.json"
    assert json.loads(path.read_text()) == TrafficObservation.model_json_schema(
        mode="serialization"
    )
    with TestClient(app) as client:
        root = "/api/v2/cameras"
        assert (
            client.get(f"{root}/CAM_ITS_HCMC_0104/observation?include_preview=true").status_code
            == 403
        )
        obs = client.get(f"{root}/{SOURCE}/observation").json()["traffic_observation"]
        assert obs["source_type"] == "REPLAY" and obs["boxes"] is None
        assert obs["flow_vph"] is obs["wait_s"] is None
