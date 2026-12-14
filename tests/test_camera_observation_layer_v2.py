import json
import threading
from datetime import datetime, timedelta, timezone

import pytest
from PIL import Image

from ai.calibration.camera_roi import load_profile
from ai.detection.camera_perception import CameraPerception, TrafficObservation, VehiclePath
from ai.detection.yolo_detector import Detection
from ai.localization.observation_layer import ground_layer
from apps.api.src.camera_ingestion import CameraStream, SourceInfo
from apps.api.src.camera_providers import Frame
from data.cameras.generate_fixture import replay_bytes
from simulation.experiments.export_observation_grid import OUTPUT, grid_profile, grid_replay


def test_grid_reproduction_and_independent_checkpoints():
    replay = grid_replay()
    expected = json.loads(OUTPUT.read_bytes())
    assert replay["check_errors_m"] == pytest.approx([0.05, 0])
    assert load_profile(replay["source"]).metric_model is None
    assert replay["clip_sha256"] == expected["clip_sha256"]
    for i, frame in enumerate(replay["frames"]):
        layer = frame["ground"]
        assert layer["check_rmse_m"] == pytest.approx(0.05 / 2**0.5)
        assert frame["count"] == 1
        assert frame["occupancy"] == pytest.approx(32 / 888)
        if not i:
            assert layer["tracks"] == []
            continue
        (track,) = layer["tracks"]
        assert track["id"] == 1
        assert track["times_s"][-1] == layer["clock_s"] == i / 6
        assert track["points"][-1] == pytest.approx([2.75 + 2 * i, 2.875])
        assert track["points"][-1] == pytest.approx(
            expected["frames"][i]["ground"]["tracks"][0]["points"][-1]
        )
        assert track["radius_m"] == pytest.approx(0.05 + (0.25**2 + 0.125**2) ** 0.5)


def observation(points):
    profile = grid_profile()
    return TrafficObservation(
        source_id=profile.camera_id,
        source_type="REPLAY",
        mode=profile.mode,
        media_time_s=1,
        captured_at=None,
        ingested_at=None,
        roi_version=1,
        calibration_version=1,
        quality="USABLE",
        edge_id=profile.edge_id,
        temporal_status="TRACKING",
        trajectories=[VehiclePath(track_id=4, label="car", points=points)],
    )


@pytest.mark.parametrize(
    "points",
    [
        [(0.9, 0.4, 0.3), (1, 0.45, 0.9)],  # outside ROI
        [(0.9, 0.2, 0.49), (1, 0.4, 0.49)],  # crosses a masked patch
        [(0.9, 0.3, 0.3), (1, 1.05, 0.3)],  # outside image
        [(0.7, 0.4, 0.3), (1, 0.45, 0.3)],  # gap
        [(1.1, 0.4, 0.3), (1, 0.45, 0.3)],  # reversal
        [(0.8, 0.4, 0.3), (0.9, 0.45, 0.3)],  # no current contact
    ],
)
def test_no_extrapolation_through_hidden_or_missing_points(points):
    assert not ground_layer(
        observation(points), grid_profile(), "a", allow_tracks=True, stale=False
    )["tracks"]


def test_no_identity_across_streams_resets_or_gaps():
    profile = grid_profile()
    pipeline = CameraPerception(lambda _: [])
    frame = Image.frombytes("L", (64, 32), replay_bytes().split(b"FRAME\n", 1)[1][:2048])
    obs = observation([])
    sessions = []
    for t, source in [(0, "a"), (0.1, "a"), (0.2, "b"), (0.1, "b"), (2, "b")]:
        pipeline.process(
            obs.model_copy(update={"source_id": source, "media_time_s": t}), frame, profile
        )
        sessions.append(pipeline.session_id)
    assert sessions[0] == sessions[1]
    assert len(set(sessions)) == 4


def test_camera_stream_filters_untrusted_layers_and_expires(monkeypatch):
    profile = grid_profile()
    image = Image.frombytes("L", (64, 32), replay_bytes().split(b"FRAME\n", 1)[1][:2048])

    class Source:
        index = 0
        conditions = ()

        def read(self, _):
            self.index += 1
            return Frame(
                image,
                datetime.now(timezone.utc),
                media_time_s=self.index / 10,
                conditions=self.conditions,
            )

    monkeypatch.setattr("apps.api.src.camera_ingestion.load_profile", lambda _: profile)

    def stream(preview):
        src = SourceInfo(profile.camera_id, "fixture", "REPLAY", "PROJECT_FIXTURE", "T65", preview)
        camera = CameraStream(src, Source(), threading.BoundedSemaphore(1), 0, 0, 10)
        camera.perception = CameraPerception(
            lambda _: [Detection((0.3, 0.2, 0.4, 0.3), 0.8, 0, "car")]
        )
        return camera

    camera = stream(True)
    assert camera.observe()[0]["ground_layer"]["status"] == "WAITING"
    meta = camera.observe()[0]
    first = meta["ground_layer"]["tracks"][0]["id"]
    assert first.startswith(profile.camera_id + "/")
    camera.provider.conditions = ("OCCLUDED",)
    blocked = camera.observe()[0]
    assert blocked["ground_layer"]["status"] == "OCCLUDED"
    assert (
        not blocked["ground_layer"]["tracks"] and blocked["traffic_observation"]["counts"] is None
    )
    camera.provider.conditions = ()
    camera.observe()
    assert camera.observe()[0]["ground_layer"]["tracks"][0]["id"] != first
    camera.next_read = float("inf")
    camera.capture -= timedelta(seconds=12)
    stale = camera.observe()[0]["ground_layer"]
    assert stale["status"] == "STALE" and not stale["tracks"]
    restricted = stream(False)
    restricted.observe()
    assert not restricted.observe()[0]["ground_layer"]["tracks"]


def test_snapshot_and_unregistered_clip_never_emit_paths():
    obs = observation([(0.9, 0.3, 0.3), (1, 0.4, 0.3)])
    profile = grid_profile()

    def status(sample, roi):
        layer = ground_layer(sample, roi, "a", allow_tracks=True, stale=False)
        assert not layer["tracks"]
        return layer["status"]

    assert status(obs, load_profile(profile.camera_id)) == "BLOCKED_DATA"
    assert status(obs.model_copy(update={"source_type": "SNAPSHOT"}), profile) == "AGGREGATE_ONLY"
    assert status(obs.model_copy(update={"roi_version": 2}), profile) == "BLOCKED_DATA"
    assert status(obs.model_copy(update={"source_id": "other"}), profile) == "BLOCKED_DATA"


def test_video_uses_utc_capture_time_and_does_not_join_sessions():
    profile = grid_profile().model_copy(update={"mode": "AUTHORIZED_READ_ONLY"})
    t = datetime(2026, 1, 1, tzinfo=timezone.utc)
    obs = observation([(t.timestamp() - 0.1, 0.3, 0.3), (t.timestamp(), 0.4, 0.3)])
    obs.source_type = "VIDEO"
    obs.mode = profile.mode
    obs.captured_at = t
    first, second = [
        ground_layer(obs, profile, session, allow_tracks=True, stale=False)
        for session in ("a", "b")
    ]
    assert first["clock_s"] == t.timestamp()
    assert first["tracks"][0]["id"] != second["tracks"][0]["id"]
    obs.captured_at = None
    assert (
        ground_layer(obs, profile, "b", allow_tracks=True, stale=False)["status"] == "BLOCKED_DATA"
    )
