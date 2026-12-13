"""T80 aggregate inputs, replay provenance and paired, isolated SUMO runs."""

import json
import shutil
import threading
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from ai.calibration.camera_roi import load_profile
from ai.detection.camera_perception import CameraPerception
from ai.detection.yolo_detector import Detection
from apps.api.src import camera_ingestion
from apps.api.src.camera_ingestion import CameraStream, SourceInfo
from apps.api.src.camera_providers import Frame, LocalReplayProvider, SourceError
from apps.api.src.config import settings
from apps.api.src.main import app
from apps.api.src.routers import cameras
from apps.api.src.shadow_observation import REPLAY_ID, observed_input
from data.scripts.audit_camera_sources import REGISTRY
from simulation.experiments import shadow_corridor as shadow

BLOCKED = "/api/v2/cameras/CAM_ITS_HCMC_0104/shadow"


def feed(monkeypatch, kind, *, age=0, confidence=0.92):
    # A controlled frame and test detector exercise the real ingestion and T69 estimator.
    info = SourceInfo("mock", "Controlled", kind, "AUTHORIZED", "Test only", False)
    profile = load_profile(REPLAY_ID).model_copy(
        update={
            "mode": "AUTHORIZED_READ_ONLY",
            "camera_id": info.id,
        }
    )
    monkeypatch.setattr(camera_ingestion, "load_profile", lambda _: profile)
    frame = LocalReplayProvider.decode((REGISTRY.parent / "traffic_replay.y4m").read_bytes(), 6)
    capture = datetime.now(timezone.utc) - timedelta(seconds=age)
    provider = Mock()
    provider.read.return_value = Frame(frame.image, captured_at=capture)
    stream = CameraStream(info, provider, threading.BoundedSemaphore(1), 1, 2, 30)
    stream.perception = CameraPerception(
        lambda _: [Detection((0.32, 0.2, 0.44, 0.36), confidence, 2, "car")]
    )
    return info, stream


@pytest.mark.parametrize("kind", ["SNAPSHOT", "VIDEO"])
def test_permitted_stream_transfers_only_reviewed_aggregates(monkeypatch, kind):
    info, stream = feed(monkeypatch, kind)
    result = observed_input(info, stream)
    assert result["mode"] == "AUTHORIZED_READ_ONLY" and result["fallback_reason"] is None
    assert result["state"] == "FREE" and result["count"] == 1 and result["occupancy"] > 0
    assert result["confidence"] == pytest.approx(0.92)
    assert result["captured_at"] <= result["ingested_at"]
    assert result["flow_vph"] is None
    assert not {"boxes", "trajectories", "preview_png"} & result.keys()
    meta, _ = stream.observe(False)
    meta["congestion"]["flow_vph"] = 360
    cached = Mock()
    cached.observe.return_value = meta, None
    assert observed_input(info, cached)["flow_vph"] is None
    meta["coverage"]["status"] = "METRIC"
    assert observed_input(info, cached)["flow_vph"] == (360 if kind == "VIDEO" else None)


@pytest.mark.parametrize(
    ("condition", "reason"),
    [
        ("offline", "OFFLINE"),
        ("stale", "STALE"),
        ("uncertain", "NO_REVIEWED_BAND"),
    ],
)
def test_fallback_keeps_manual_label_separate(monkeypatch, condition, reason):
    info, stream = feed(
        monkeypatch,
        "VIDEO",
        age=60 if condition == "stale" else 0,
        confidence=0.4 if condition == "uncertain" else 0.92,
    )
    if condition == "offline":
        stream = Mock()
        stream.observe.side_effect = SourceError("OFFLINE")
    result = observed_input(info, stream)
    assert result["source_id"] == REPLAY_ID and result["mode"] == "DEMO_FIXTURE"
    assert result["fallback_reason"] == reason and result["method"] == "MANUAL_REVIEW"
    assert result["captured_at"] is result["flow_vph"] is result["confidence"] is None
    assert result["media_time_s"] == 1 and result["preview_png"]


@pytest.mark.parametrize("band", shadow.BANDS)
def test_stock_and_demand_use_band_and_seed(band):
    spec = json.loads((shadow.SOURCE / "manifest.json").read_bytes())
    route = [f"408246393#{i}" for i in range(7)]
    root, inputs = shadow.seed_traffic(spec, route, band, 80)
    assert ET.tostring(root) == ET.tostring(shadow.seed_traffic(spec, route, band, 80)[0])
    assert ET.tostring(root) != ET.tostring(shadow.seed_traffic(spec, route, band, 81)[0])
    rows, (low, high), _ = shadow.BANDS[band]
    main = [v for v in root.findall("vehicle") if v.get("id").startswith("main_")]
    assert low <= len(main) == inputs["arterial_arrivals"] <= high
    assert len(root.findall("vehicle[@route='approach']")) == 3 * rows
    assert root.find("vehicle[@id='ev']").get("depart") == "60"


def test_no_unknown_as_zero_or_fake_simulator(monkeypatch):
    with pytest.raises(ValueError, match="band"):
        shadow.run_pair("UNKNOWN")
    monkeypatch.setattr(shadow.shutil, "which", lambda _: None)
    with TestClient(app) as client:
        assert client.post(BLOCKED).status_code == 503
        assert client.post("/api/v2/cameras/not-registered/shadow").status_code == 404
        monkeypatch.setattr(settings, "SAFETY_MODE", "OBSERVE")
        assert client.post(BLOCKED).status_code == 403


def test_shadow_route_has_no_client_target_or_program(monkeypatch):
    run = Mock(return_value={"mode": "ISOLATED_SUMO"})
    monkeypatch.setattr(cameras, "run_pair", run)
    with TestClient(app) as client:
        response = client.post(BLOCKED, json={"target": "external", "state": "HEAVY", "seed": 99})
        assert response.status_code == 200
        run.assert_called_once_with("FREE")
        assert response.json()["observed"]["fallback_reason"] == "BLOCKED_EXTERNAL"
        assert response.headers["cache-control"] == "no-store"
        assert client.post(BLOCKED + "/execute").status_code == 404
        with cameras._shadow_slot:
            assert client.post(BLOCKED).status_code == 429


def test_paired_sumo_through_api(monkeypatch):
    if not shutil.which("netconvert") or not shutil.which("sumo"):
        pytest.skip("Install SUMO and netconvert for the paired replay")
    with TestClient(app) as client:
        response = client.post(BLOCKED)
        assert response.status_code == 200
        data = response.json()
        assert data["observed"]["source_type"] == "REPLAY"
        sim = data["simulated"]
        assert sim["mode"] == "ISOLATED_SUMO" and sim["inputs"]["state"] == "FREE"
        assert sim["plan"]["target"] == "SUMO_ONLY" and sim["plan"]["gateway"] == "ACCEPTED"
        baseline, v2 = sim["runs"]["baseline"], sim["runs"]["v2"]
        assert baseline["network_sha256"] != v2["network_sha256"]
        assert baseline["demand_sha256"] == v2["demand_sha256"]
        assert baseline["seed"] == v2["seed"] == 80
        assert baseline["vehicles"] == v2["vehicles"]
        assert all(r["arrival_s"] > r["scene_s"] + 20 for r in (baseline, v2))
        monkeypatch.setitem(shadow.BANDS, "FREE", (1, (30, 59), 100))
        assert client.post(BLOCKED).status_code == 503
