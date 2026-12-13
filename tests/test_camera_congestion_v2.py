import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ai.calibration.camera_roi import CongestionThresholds, ROIProfile, load_profile
from ai.detection.camera_perception import CameraPerception, TrafficObservation, VehiclePath
from ai.detection.yolo_detector import Detection
from ai.state.camera_congestion import CameraCongestion
from ai.state.evaluate_camera_congestion import score
from apps.api.src.camera_ingestion import CameraStream, SourceInfo
from apps.api.src.camera_providers import Frame, LocalReplayProvider
from apps.api.src.main import app

SOURCE = "clearway-road-replay"
EPOCH = datetime(2026, 12, 11, tzinfo=timezone.utc)


def sample(t=0, occupancy=0.04, **fields):
    return TrafficObservation.model_validate(
        {
            "source_id": SOURCE,
            "mode": "DEMO_FIXTURE",
            "source_type": "SNAPSHOT",
            "roi_version": 1,
            "captured_at": EPOCH + timedelta(seconds=t),
            "ingested_at": EPOCH + timedelta(seconds=t),
            "counts": {"car": 1},
            "occupancy_proxy": occupancy,
            "mean_confidence": 0.8,
            "quality": "USABLE",
            **fields,
        }
    )


@pytest.mark.parametrize(
    ("ratio", "state"), [(0.04, "FREE"), (0.15, "MODERATE"), (0.30, "HEAVY"), (0.65, "CRITICAL")]
)
def test_reviewed_load_levels_depend_on_roi_occupancy(ratio, state):
    profile = load_profile(SOURCE)
    out = CameraCongestion().estimate(sample(occupancy=ratio), profile, "FRESH")
    assert out.state == state and out.count == 1 and out.confidence == 0.8
    assert out.density_veh_per_100m2 is out.speed_kmh is out.queue_length_m is out.flow_vph is None
    assert out.occupancy_proxy == ratio and out.threshold_reference


def surveyed_profile():
    data = load_profile(SOURCE).model_dump()
    data["congestion"]["occupancy_bands"] = (0.2, 0.4, 0.7)
    # 0.5 metres per pixel on each axis; independent verification point.
    pairs = [(p, (p[0] / 2, p[1] / 2)) for p in [(0, 0), (63, 0), (63, 31), (0, 31), (30, 9)]]
    data["survey"] = {
        "reference": "test grid",
        "max_error_m": 0.01,
        "fit": pairs[:4],
        "checks": pairs[4:],
    }
    return ROIProfile.model_validate(data)


def test_profile_specific_thresholds_and_checked_metric_area():
    profile = surveyed_profile()
    data = profile.model_dump()
    out = CameraCongestion().estimate(
        sample(occupancy=0.15, calibration_version=1), profile, "FRESH"
    )
    assert out.state == "FREE" and out.visible_area_m2 == pytest.approx(888 / 4)
    assert out.density_veh_per_100m2 == pytest.approx(100 / 222)
    moving = sample(
        source_type="VIDEO",
        temporal_status="TRACKING",
        calibration_version=1,
        speed_kmh=4.5,
        queue_length_m=8,
    )
    checked = CameraCongestion().estimate(moving, profile, "FRESH")
    assert checked.speed_kmh == 4.5 and checked.queue_length_m == 8
    moving.calibration_version = None
    unchecked = CameraCongestion().estimate(moving, profile, "FRESH")
    assert (
        unchecked.speed_kmh is unchecked.queue_length_m is unchecked.density_veh_per_100m2 is None
    )
    with pytest.raises(ValidationError):
        CongestionThresholds.model_validate(
            {**data["congestion"], "occupancy_bands": [0.2, 0.21, 0.7]}
        )


def test_missing_evidence_and_stale_cached_sample_reset_history():
    profile = load_profile(SOURCE)
    estimator = CameraCongestion()
    first = sample()
    valid = estimator.estimate(first, profile, "FRESH")
    assert estimator.estimate(first, profile, "FRESH") is valid
    stale = estimator.estimate(first, profile, "STALE")
    assert stale.state == "UNKNOWN" and stale.count is stale.occupancy_proxy is None
    assert stale.uncertainty == "UNASSESSED" and stale.switch_margin is None
    for obs in (
        sample(captured_at=None),
        sample(quality="UNKNOWN", quality_flags=["RAIN"]),
        sample(roi_version=3),
    ):
        assert estimator.estimate(obs, profile, "FRESH").state == "UNKNOWN"
    empty = estimator.estimate(
        sample(counts={"car": 0}, mean_confidence=None, occupancy=0), profile, "FRESH"
    )
    assert empty.count == 0 and empty.state == "UNKNOWN"
    unreviewed = profile.model_copy(update={"congestion": None})
    assert estimator.estimate(sample(), unreviewed, "FRESH").reason == "NO_REVIEWED_LOAD_BANDS"
    assert estimator.estimate(sample(model_id="new model"), profile, "FRESH").state == "UNKNOWN"


def test_switch_margin_tracks_history_and_resets_for_unknown_quality():
    profile = load_profile(SOURCE)
    estimator = CameraCongestion()
    first = estimator.estimate(sample(0, 0.1), profile, "FRESH")
    assert first.switch_margin == pytest.approx(0.023)
    assert first.uncertainty == "AWAY_FROM_SWITCH"
    near = estimator.estimate(sample(2, 0.13), profile, "FRESH")
    assert near.switch_margin == pytest.approx(0.008)
    assert near.uncertainty == "NEAR_SWITCH"
    unknown = estimator.estimate(sample(3, quality="UNKNOWN"), profile, "FRESH")
    assert unknown.switch_margin is None and unknown.uncertainty == "UNASSESSED"
    assert estimator.estimate(sample(4, 0.11), profile, "FRESH").state == "MODERATE"


def test_smoothing_hysteresis_and_temporal_resets():
    profile = load_profile(SOURCE)
    estimator = CameraCongestion()

    def run(t, ratio):
        return estimator.estimate(sample(t, ratio), profile, "FRESH")

    assert run(0, 0.1).state == "FREE"
    assert run(2, 0.13).smoothed_occupancy == pytest.approx(0.115)
    assert run(4, 0.125).state == "FREE"
    assert run(6, 0.14).state == "MODERATE"
    assert run(8, 0.08).state == "MODERATE"
    assert run(10, 0.06).state == "FREE"
    assert run(25, 0.6).state == "CRITICAL"
    assert run(5, 0.01).state == "FREE"


def test_video_rate_is_unique_crossings_per_observed_window():
    estimator = CameraCongestion()
    profile = surveyed_profile()

    def x(j):
        return 0.55 if j < 20 or 50 <= j < 70 else 0.75

    def tracked(i, y=0.3):
        now = EPOCH.timestamp() + i / 10
        path = VehiclePath(
            track_id=73, label="car", points=[(now - 0.1, x(i - 1), y), (now, x(i), y)]
        )
        return sample(
            i / 10,
            source_type="VIDEO",
            calibration_version=1,
            temporal_status="TRACKING",
            trajectories=[path],
        )

    uncalibrated = CameraCongestion()
    proxy = load_profile(SOURCE)
    for i in range(100):
        assert estimator.estimate(tracked(i), profile, "FRESH").flow_vph is None
        uncalibrated.estimate(tracked(i), proxy, "FRESH")
    assert uncalibrated.estimate(tracked(100), proxy, "FRESH").flow_vph is None
    assert estimator.estimate(tracked(100), profile, "FRESH").flow_vph == 360
    assert estimator.estimate(tracked(105), profile, "FRESH").flow_vph is None
    for i in range(106, 206):
        out = estimator.estimate(tracked(i, 0.95), profile, "FRESH")
    assert out.flow_vph == 0
    assert estimator.estimate(sample(21), profile, "FRESH").flow_vph is None


def test_evaluation_charges_abstentions_and_reports_empty_slices():
    rows = [
        {"count": 2, "predicted_count": 1, "state": "FREE", "prediction": "FREE"},
        {"count": 1, "predicted_count": None, "state": "HEAVY", "prediction": "UNKNOWN"},
    ]
    result = score(rows)
    assert result["count_mae"] == 1 and result["count_coverage"] == 0.5
    assert result["macro_f1_supported_states"] == result["state_coverage"] == 0.5
    assert result["confusion_matrix"]["HEAVY"]["UNKNOWN"] == 1
    assert score([])["count_mae"] is score([])["macro_f1_supported_states"] is None


def test_uncalibrated_replay_never_reports_metric_flow():
    clip = (Path(__file__).resolve().parents[1] / "data/cameras/traffic_replay.y4m").read_bytes()
    background = LocalReplayProvider.decode(clip, 0).image

    class Feed:
        index = -1

        def read(self, etag):
            self.index += 1
            return Frame(background, media_time_s=self.index / 10)

    feed = Feed()
    info = SourceInfo(SOURCE, "Test stream", "REPLAY", "PROJECT_FIXTURE", "Test", False)
    stream = CameraStream(info, feed, threading.BoundedSemaphore(1), 0, 0, 60)

    def detect(_):
        left = min(45, 18 + feed.index / 3) / 64
        return [Detection((left, 0.2, left + 0.12, 0.36), 0.9, 2, "car")]

    stream.perception = CameraPerception(detect)
    for _ in range(101):
        metadata, preview = stream.observe()
    observation = metadata["traffic_observation"]
    assert preview is observation["boxes"] is observation["trajectories"] is None
    assert observation["flow_vph"] is metadata["congestion"]["flow_vph"] is None
    assert not observation["metric_availability"]["flow_vph"]


def test_dashboard_observation_has_source_and_explicit_unknowns():
    with TestClient(app) as client:
        res = client.get(f"/api/v2/cameras/{SOURCE}/observation").json()
        out = res["congestion"]
        assert res["source_id"] == SOURCE and out["state"] == "UNKNOWN" and out["reason"]
        assert out["density_veh_per_100m2"] is out["flow_vph"] is None
        assert res["traffic_observation"]["flow_vph"] is None
        assert client.get("/api/v2/cameras/CAM_ITS_HCMC_0104/observation").status_code == 403
