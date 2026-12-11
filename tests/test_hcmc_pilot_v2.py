import copy
import json

import pytest
from PIL.PngImagePlugin import PngInfo
from pydantic import ValidationError

from ai.calibration.camera_roi import load_profile
from apps.api.src.camera_providers import LocalReplayProvider
from data.scripts import validate_hcmc_pilot as pilot


@pytest.fixture
def data():
    return json.loads(pilot.MANIFEST.read_bytes())


def freeze(directory, data):
    path = directory / "manifest.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    path.with_suffix(".sha256").write_text(pilot.text_digest(path), encoding="ascii")
    return path


def test_public_release_reconciles_registry_and_frozen_holdout(data):
    result = pilot.run()
    assert result["split_frames"] == {"train": 0, "val": 0, "test": 3}
    for camera in ["CAM_ITS_HCMC_0104", "CAM_ITS_HCMC_0522"]:
        assert result["sources"][camera] == {
            "status": "BLOCKED_EXTERNAL",
            "sessions": 0,
            "reviewed_frames": 0,
            "metrics": None,
        }
    labels = json.loads((pilot.REGISTRY.parent / "congestion_holdout.json").read_bytes())
    assert [(s["frame"], s["count"], s["congestion"]) for s in data["sessions"][0]["samples"]] == [
        (s["frame"], s["count"], s["state"]) for s in labels["samples"]
    ]


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("rgb_sha256", "1" * 64, "RGB digest"),
        ("road_px", 889, "road area"),
        ("occupied_px", 31, "occupancy"),
        ("queue_m", 0, "metric calibration"),
        ("time_s", 1.1, "clock"),
        ("clearance", {"green_s": 1, "cleared_s": 1.5}, "clearance"),
    ],
)
def test_rehashed_manifest_still_checked_against_evidence(tmp_path, data, field, value, reason):
    data["sessions"][0]["samples"][0][field] = value
    with pytest.raises(ValueError, match=reason):
        pilot.run(freeze(tmp_path, data))


def test_digest_and_split_leakage(tmp_path, data):
    path = freeze(tmp_path, data)
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="Manifest SHA"):
        pilot.run(path)
    row = data["sessions"][0]
    other = copy.deepcopy(row)
    other.update(session_id="other", split="train")
    data["sessions"].append(other)
    with pytest.raises(ValueError, match="Cameras shared"):
        pilot.run(freeze(tmp_path, data))
    other["camera_id"] = "other"
    with pytest.raises(ValueError, match="Parent clip"):
        pilot.run(freeze(tmp_path, data))
    other["parent_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="Duplicate frame"):
        pilot.run(freeze(tmp_path, data))


def test_field_snapshot_requires_own_rights_review_and_no_temporal_labels(
    tmp_path, data, monkeypatch
):
    s = data["sessions"][0]
    source = "CAM_ITS_HCMC_0104"
    s.update(
        camera_id=source,
        mode="HCMC_FIELD",
        kind="SNAPSHOT",
        parent_sha256=None,
        license="test-only",
        privacy="REDACTION_REVIEWED",
        captured_start="2026-12-10T22:00:00Z",
        local_day="2026-12-11",
    )
    s["samples"] = s["samples"][:1]
    sample = s["samples"][0]
    sample["image_file"] = "reviewed.png"
    path = freeze(tmp_path, data)
    with pytest.raises(ValueError, match="Missing dataset grant"):
        pilot.run(path)
    grant_file = tmp_path / "grants.json"
    grant_file.write_text(
        json.dumps(
            [
                {
                    "camera_id": source,
                    "session_id": s["session_id"],
                    "license": "test-only",
                    "reference": "unit test only",
                    "uses": ["store_redacted", "annotate", "evaluate"],
                }
            ]
        )
    )
    profile = load_profile("clearway-road-replay").model_copy(
        update={"camera_id": source, "mode": "AUTHORIZED_READ_ONLY"}
    )
    monkeypatch.setattr(pilot, "load_profile", lambda _: profile)
    monkeypatch.setattr(pilot, "DIRECTORY", tmp_path)
    profile_path = tmp_path / f"{source}.json"
    profile_path.write_text(profile.model_dump_json())
    s["roi_sha256"] = pilot.text_digest(profile_path)
    media = tmp_path / "media"
    media.mkdir()
    clip = (pilot.REGISTRY.parent / "traffic_replay.y4m").read_bytes()
    image = LocalReplayProvider.decode(clip, 6).image
    png = media / "reviewed.png"
    image.save(png)
    assert (
        pilot.run(freeze(tmp_path, data), grants_path=grant_file)["sources"][source][
            "reviewed_frames"
        ]
        == 1
    )
    metadata = PngInfo()
    metadata.add_text("comment", "test")
    image.save(png, pnginfo=metadata)
    with pytest.raises(ValueError, match="metadata-scrubbed"):
        pilot.run(path, grants_path=grant_file)
    for field, value in [("queue_m", 0), ("clearance", {"green_s": 1, "cleared_s": 1.5})]:
        with pytest.raises(ValidationError, match="Temporal labels"):
            pilot.Session.model_validate({**s, "samples": [{**sample, field: value}]})
    with pytest.raises(ValidationError, match="HCMC day"):
        pilot.Session.model_validate({**s, "local_day": "2026-12-10"})
    with pytest.raises(ValueError, match="local media filename"):
        pilot.private_file(media, "../manifest.json")


def test_metrics_score_independent_labels_and_abstentions():
    row = {
        "state": "FREE",
        "count": None,
        "predicted_count": 2,
        "prediction": "UNKNOWN",
        "occupancy": 0.25,
        "predicted_occupancy": 0.125,
        "queue": None,
        "predicted_queue": None,
        "clearance": None,
    }
    out = pilot.metrics([row, {**row, "state": "UNKNOWN", "count": 1, "occupancy": None}])
    assert out["count_labels"] == 1 and out["count_mae"] == 1
    assert out["occupancy_labels"] == 1 and out["occupancy_mae"] == 0.125
    assert out["congestion_labels"] == 1 and out["state_coverage"] == 0
    assert out["confusion_matrix"]["FREE"]["UNKNOWN"] == 1
    assert out["queue_mae"] is out["clearance_mae_s"] is None


def test_test_split_evaluation_uses_full_replay_context(monkeypatch):
    from ai.detection.camera_perception import CameraPerception

    evaluated = []

    def detect(image):
        evaluated.append(image.size)
        return []

    monkeypatch.setattr(pilot, "CameraPerception", lambda: CameraPerception(detect))
    result = pilot.run(evaluate=True)
    metrics = result["sources"]["clearway-road-replay"]["metrics"]
    assert len(evaluated) == 11 and metrics["test_frames"] == 3
    assert metrics["count_mae"] == 1 and metrics["occupancy_mae"] == pytest.approx(32 / 888)
    assert metrics["confusion_matrix"]["FREE"]["UNKNOWN"] == 3


def test_video_clearance_requires_both_bounds_in_the_session(data):
    session = data["sessions"][0]
    label = session["samples"][0]
    label["clearance"] = {"green_s": 1, "cleared_s": 1.5}
    event = pilot.Session.model_validate(session).samples[0].clearance
    assert event.cleared_s - event.green_s == 0.5
    for invalid in (
        {"green_s": 1.1, "cleared_s": 1.5},
        {"green_s": 1, "cleared_s": 2.1},
        {"green_s": 1, "cleared_s": 0.5},
    ):
        label["clearance"] = invalid
        with pytest.raises(ValidationError, match="Clearance"):
            pilot.Session.model_validate(session)
