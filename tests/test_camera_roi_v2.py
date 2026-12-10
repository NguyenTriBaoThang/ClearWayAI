import json
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageChops
from pydantic import ValidationError

from ai.calibration import camera_roi
from ai.calibration.camera_roi import ROIProfile, load_profile
from ai.calibration.homography import transform_points, validate_survey
from apps.api.src.camera_ingestion import CameraStream, SourceInfo
from apps.api.src.camera_providers import Frame
from apps.api.src.main import app
from data.cameras.generate_fixture import replay_bytes

REPLAY = "clearway-road-replay"
ROOT = Path(__file__).resolve().parents[1]


def frame_at(index):
    data = replay_bytes().split(b"\n", 1)[1]
    offset = index * (6 + 3072) + 6
    return Image.frombytes("L", (64, 32), data[offset : offset + 2048]).convert("RGB")


def test_replay_regions_match_authoring_coordinates_and_all_frames():
    p = load_profile(REPLAY)
    assert p and p.roi_version == 1 and p.metric_model is None
    assert p.direction == "EB" and p.edge_id == "edge_west_to_a"
    assert all(p.pose_matches(frame_at(i)) for i in range(12))
    assert p.geometry.stop_line == ((40, 3), (40, 15))
    assert min(x for x, _ in p.geometry.downstream) > 40
    assert max(y for _, y in p.geometry.road_surface) < 22
    assert frame_at(0).getpixel(p.geometry.static_masks[0][-1])[0] == 180


@pytest.mark.parametrize(
    "polygon",
    [
        [[1, 1], [2, 2], [3, 3]],
        [[0, 0], [7, 6], [0, 8], [5, 0]],
        [[1, 1], [7, 1], [1, 1]],
        [[-1, 1], [5, 1], [2, 5]],
    ],
)
def test_invalid_geometry_is_rejected(polygon):
    payload = load_profile(REPLAY).model_dump()
    payload["geometry"]["road_surface"] = polygon
    with pytest.raises(ValidationError):
        ROIProfile.model_validate(payload)


def test_independent_metric_check_and_persisted_scale(tmp_path):
    # Analytical test grid, 0.5 m/px in x and 0.25 m/px in y.
    fit = [((0, 0), (0, 0)), ((60, 0), (30, 0)), ((60, 28), (30, 7)), ((0, 28), (0, 7))]
    checks = [((12, 8), (6.03, 2.04)), ((40, 16), (20, 4))]
    payload = load_profile(REPLAY).model_dump()
    payload["survey"] = {
        "reference": "analytical test grid",
        "fit": fit,
        "checks": checks,
        "max_error_m": 0.06,
    }
    profile = ROIProfile.model_validate(payload)
    path = tmp_path / "survey.json"
    path.write_text(profile.model_dump_json(), encoding="utf-8")
    model = ROIProfile.model_validate_json(path.read_bytes()).metric_model
    assert model["local_m_per_px_xy"] == pytest.approx([0.5, 0.25])
    assert model["check_rmse_m"] == pytest.approx(np.sqrt(0.05**2 / 2))
    np.testing.assert_allclose(transform_points(model["homography"], [(20, 12)]), [[10, 3]])
    with pytest.raises(ValueError, match="distinct"):
        validate_survey(fit, [fit[1]], 0.06)
    with pytest.raises(ValueError, match="budget"):
        validate_survey(fit, checks, 0.04)
    with pytest.raises(ValueError, match="Degenerate"):
        validate_survey([((i, i), (i, 0)) for i in range(4)], checks, 1)


@pytest.mark.parametrize(
    "change",
    [
        lambda im: ImageChops.offset(im, 0, 3),
        lambda im: im.crop((8, 4, 56, 28)).resize(im.size),
        lambda im: im.resize((128, 64)),
        lambda im: Image.new("RGB", im.size),
    ],
)
def test_pose_change_latches_until_new_review_and_missing_file_fails_closed(
    tmp_path, monkeypatch, change
):
    profile = load_profile(REPLAY)
    path = tmp_path / f"{REPLAY}.json"
    path.write_text(profile.model_dump_json())
    monkeypatch.setattr(camera_roi, "DIRECTORY", tmp_path)

    class Source:
        image = frame_at(0)

        def read(self, etag):
            return Frame(self.image)

    source = Source()
    info = SourceInfo(REPLAY, "test", "REPLAY", "PROJECT_FIXTURE", "test", False)
    stream = CameraStream(info, source, threading.BoundedSemaphore(1), 0, 0, 30)
    assert stream.observe()[0]["coverage"]["status"] == "PROXY_ONLY"
    source.image = change(source.image)
    rejected = stream.observe()[0]["coverage"]
    assert rejected["status"] == "UNKNOWN" and rejected["reason"] == "POSE_CHANGED"
    assert rejected["geometry"] is rejected["metric_model"] is None
    source.image = frame_at(0)
    assert stream.observe()[0]["coverage"]["status"] == "UNKNOWN"
    path.write_text(profile.model_copy(update={"roi_version": 2}).model_dump_json())
    assert stream.observe()[0]["coverage"]["status"] == "PROXY_ONLY"
    path.unlink()
    assert stream.health()["coverage"]["status"] == "UNKNOWN"
    path.write_text("{broken")
    assert stream.observe()[0]["coverage"]["geometry"] is None


def test_catalog_observation_and_blocked_coverage():
    client = TestClient(app)
    root = "/api/v2/cameras"
    rows = {s["id"]: s for s in client.get(root).json()}
    assert all("roi_version" in row and "coverage_status" in row for row in rows.values())
    blocked = "CAM_ITS_HCMC_0104"
    assert rows[blocked]["roi_version"] == 0
    assert client.get(f"{root}/{blocked}/health").json()["coverage"]["status"] == "UNKNOWN"
    result = client.get(f"{root}/{REPLAY}/observation?include_preview=true").json()
    assert result["preview_png"] and result["coverage"]["edge_id"] == "edge_west_to_a"
    assert result["coverage"]["available_proxies"] == ["count", "occupancy_proxy"]
    assert result["coverage"]["metric_model"] is None


def test_annotation_command_round_trip(tmp_path):
    p = load_profile(REPLAY)
    shapes = tmp_path / "shapes.json"
    shapes.write_text(
        json.dumps({**p.geometry.model_dump(), "pose_boxes": [a.box for a in p.anchors]})
    )
    out = tmp_path / "roi.json"
    args = [
        sys.executable,
        "-m",
        "ai.calibration.annotate_roi",
        "--replay",
        "--camera-id",
        REPLAY,
        "--source-reference",
        "test fixture",
        "--edge",
        p.edge_id,
        "--direction",
        "EB",
        "--direction-evidence",
        "upper lane moving right",
        "--version",
        "2",
        "--annotations",
        str(shapes),
        "--output",
        str(out),
    ]
    subprocess.run(args, cwd=ROOT, check=True)
    saved = ROIProfile.model_validate_json(out.read_bytes())
    assert (
        saved.roi_version == 2 and saved.pose_matches(frame_at(7)) and saved.geometry == p.geometry
    )
