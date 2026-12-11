import base64
import io
import json
import threading
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from apps.api.src.camera_ingestion import CameraStream, SourceInfo
from apps.api.src.camera_providers import (
    AuthorizedSnapshotProvider,
    AuthorizedVideoProvider,
    CameraPolicy,
    Grant,
    SourceError,
)
from apps.api.src.config import settings
from apps.api.src.main import app
from apps.api.src.routers.cameras import Catalog, _load_catalog, camera_catalog

HOST = "reviewed.example"
POLICY = CameraPolicy(hosts={HOST: "93.184.216.34"}, max_bytes=4096)


def grant(**changes):
    return Grant.model_validate(
        {
            "id": "approved",
            "name": "Mock camera",
            "source_type": "SNAPSHOT",
            "url": f"https://{HOST}/media",
            "rights_status": "AUTHORIZED",
            "authorization_ref": "mock-grant",
            "attribution": "Test fixture",
            "allow_preview": True,
            "allowed_poll_interval": 2,
            "cache_ttl_s": 0.05,
            "stale_after_s": 30,
            **changes,
        }
    )


def picture(fmt="PNG") -> bytes:
    image = Image.new("RGB", (32, 24), "red")
    image.paste("blue", (10, 0, 32, 24))
    out = io.BytesIO()
    image.save(out, format=fmt)
    return out.getvalue()


def reply(status=200, body=None, mime="image/png", **headers):
    return httpx.Response(
        status,
        headers={"content-type": mime, **headers},
        stream=httpx.ByteStream(picture() if body is None else body),
    )


def stream(handler, **changes):
    g = grant(**changes)
    cls = AuthorizedVideoProvider if g.source_type == "VIDEO" else AuthorizedSnapshotProvider
    provider = cls(g, POLICY, httpx.MockTransport(handler))
    info = SourceInfo(g.id, g.name, g.source_type, g.rights_status, g.attribution, g.allow_preview)
    return CameraStream(
        info,
        provider,
        threading.BoundedSemaphore(1),
        g.allowed_poll_interval,
        g.cache_ttl_s,
        g.stale_after_s,
    )


def test_snapshot_cache_blur_conditional_and_expiration():
    calls = []

    def serve(req):
        calls.append(req)
        return reply(304) if req.headers.get("if-none-match") else reply(etag='"frame1"')

    camera = stream(serve)
    first, png = camera.observe()
    assert first["status"] == "OK" and first["freshness"] == "UNKNOWN"
    assert first["captured_at"] is None and first["ingested_at"]
    assert png != picture() and Image.open(io.BytesIO(png)).size == (160, 120)
    assert camera.observe()[0]["ingested_at"] == first["ingested_at"]
    assert len(calls) == 1 and calls[0].headers["host"] == HOST
    assert calls[0].url.host == POLICY.hosts[HOST] and calls[0].extensions["sni_hostname"] == HOST
    camera.next_read = 0
    unchanged, _ = camera.observe()
    assert unchanged["duplicate"] and unchanged["ingested_at"] == first["ingested_at"]
    assert calls[-1].headers["if-none-match"] == '"frame1"'
    assert camera.timer
    camera.timer.join(timeout=2)
    assert camera.preview is None and not camera.health()["preview_available"]


def test_duplicate_pixels_and_capture_staleness():
    timestamp = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    camera = stream(lambda _: reply(**{"x-capture-timestamp": timestamp}))
    first, _ = camera.observe()
    assert first["status"] == first["freshness"] == "STALE"
    assert first["captured_at"] < first["ingested_at"]
    camera.next_read = 0
    assert camera.observe()[0]["duplicate"]


@pytest.mark.parametrize(
    ("status", "body", "mime", "reason"),
    [
        (403, b"", "", "FORBIDDEN"),
        (429, b"", "", "RATE_LIMITED"),
        (503, b"", "", "OFFLINE"),
        (302, b"", "", "HTTP_REJECTED"),
        (200, b"invalid", "image/jpeg", "INVALID_IMAGE"),
        (200, b"data", "text/html", "INVALID_MIME"),
        (200, b"A" * 4100, "image/jpeg", "TOO_LARGE"),
        (304, b"", "", "INVALID_RESPONSE"),
    ],
)
def test_invalid_or_unavailable_source(status, body, mime, reason):
    calls = []

    def serve(req):
        calls.append(req)
        return reply(status, body, mime, location="https://other.example", **{"retry-after": "60"})

    camera = stream(serve)
    meta, preview = camera.observe()
    assert meta["status"] == reason and preview is None and meta["ingested_at"] is None
    assert camera.observe()[0]["status"] == reason and len(calls) == 1
    if status == 429:
        assert camera.next_read - time.monotonic() > 59


def test_timeout_retries_once_and_concurrency_is_bounded(monkeypatch):
    calls = []
    delays = []

    def timeout(req):
        calls.append(req)
        raise httpx.ReadTimeout("timeout")

    camera = stream(timeout, allowed_poll_interval=1)
    monkeypatch.setattr(time, "sleep", delays.append)
    with camera.slots, pytest.raises(SourceError, match="BUSY"):
        camera.observe()
    assert camera.observe()[0]["status"] == "TIMEOUT"
    assert len(calls) == 2 and delays == [1]


@pytest.mark.parametrize(
    ("url", "hosts"),
    [
        ("http://reviewed.example/clip", POLICY.hosts),
        ("https://other.example/clip", POLICY.hosts),
        ("https://reviewed.example/clip", {HOST: "127.0.0.1"}),
    ],
)
def test_only_approved_public_tls_origin(url, hosts):
    with pytest.raises(ValueError):
        AuthorizedSnapshotProvider(grant(url=url), CameraPolicy(hosts=hosts))


def test_video_extracts_part_and_uses_only_frame_timestamp():
    timestamp = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    body = (
        b"--cam\r\nContent-Type: image/jpeg\r\nX-Capture-Timestamp: "
        + timestamp.encode()
        + b"\r\nX-Scene-Conditions: rain, other\r\n\r\n"
        + picture("JPEG")
        + b"\r\n--cam--\r\n"
    )
    camera = stream(
        lambda _: reply(body=body, mime='multipart/x-mixed-replace; boundary="cam"'),
        source_type="VIDEO",
    )
    meta, preview = camera.observe()
    assert meta["source_type"] == "VIDEO" and meta["status"] == "OK"
    assert meta["captured_at"].isoformat() == timestamp and preview
    assert "RAIN" in meta["traffic_observation"]["quality_flags"]


def test_snapshot_reads_reviewed_scene_conditions():
    camera = stream(lambda _: reply(**{"X-Scene-Conditions": "occluded, other"}))
    sample = camera.observe()[0]["traffic_observation"]
    assert "OCCLUDED" in sample["quality_flags"] and "OTHER" not in sample["quality_flags"]
    assert sample["counts"] is None


def test_snapshot_preview_strips_embedded_metadata():
    frame = Image.new("RGB", (12, 12), "gray")
    output = io.BytesIO()
    frame.save(output, format="PNG", icc_profile=b"private metadata")
    camera = stream(lambda _: reply(body=output.getvalue()))
    meta, png = camera.observe()
    assert meta["preview_available"] and png
    assert "icc_profile" not in Image.open(io.BytesIO(png)).info


def test_video_can_sample_a_length_delimited_part_without_waiting_for_another_frame():
    jpeg = picture("JPEG")
    body = (
        f"\r\n--cam\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\n\r\n".encode()
        + jpeg
    )
    camera = stream(
        lambda _: reply(body=body, mime="multipart/x-mixed-replace; boundary=cam"),
        source_type="VIDEO",
    )
    meta, _ = camera.observe()
    assert meta["status"] == "OK" and meta["captured_at"] is None


def test_replay_over_byte_limit_never_leaks_a_partial_frame():
    catalog = Catalog(POLICY, [])
    meta, preview = catalog.streams["clearway-road-replay"].observe()
    assert meta["status"] == "INVALID_REPLAY" and preview is None


def test_two_matching_frames_without_capture_time_can_be_stale():
    camera = stream(lambda _: reply())
    camera.observe()
    camera.changed_at -= 31
    camera.next_read = 0
    meta, _ = camera.observe()
    assert meta["status"] == "STALE" and meta["duplicate"] and meta["captured_at"] is None


def test_remote_catalog_requires_enabled_flag_and_separate_grant_file(monkeypatch, tmp_path):
    path = tmp_path / "grants.json"
    path.write_text(
        json.dumps([grant().model_dump(), grant(id="video", source_type="VIDEO").model_dump()])
    )
    monkeypatch.setattr(settings, "CAMERA_GRANTS_FILE", str(path))
    monkeypatch.setattr(settings, "CAMERA_POLICY_JSON", POLICY.model_dump_json())
    monkeypatch.setattr(settings, "V2_CAMERA_INGESTION_ENABLED", False)
    _load_catalog.cache_clear()
    try:
        assert "approved" not in camera_catalog().sources
        monkeypatch.setattr(settings, "V2_CAMERA_INGESTION_ENABLED", True)
        _load_catalog.cache_clear()
        assert camera_catalog().sources["approved"].source_type == "SNAPSHOT"
        assert camera_catalog().sources["video"].source_type == "VIDEO"
    finally:
        _load_catalog.cache_clear()


def test_api_replay_blocked_sources_and_preview_rights():
    no_preview = grant(allow_preview=False)
    catalog = Catalog(CameraPolicy(hosts=POLICY.hosts), [no_preview])
    app.dependency_overrides[camera_catalog] = lambda: catalog
    try:
        client = TestClient(app)
        root = "/api/v2/cameras"
        sources = client.get(root).json()
        ref = next(s for s in sources if s["rights_status"] == "BLOCKED_EXTERNAL")
        assert client.get(f"{root}/{ref['id']}/observation").status_code == 403
        assert client.get(f"{root}/{ref['id']}/health").json()["status"] == "BLOCKED_EXTERNAL"
        assert client.get(f"{root}/approved/observation?include_preview=true").status_code == 403
        assert client.get(f"{root}/approved/health").json()["status"] == "UNOBSERVED"
        assert client.get(f"{root}/missing/health").status_code == 404
        res = client.get(f"{root}/{ref['fallback_id']}/observation?include_preview=true")
        meta = res.json()
        assert res.headers["cache-control"] == "no-store"
        assert meta["mode"] == "DEMO_FIXTURE" and meta["source_type"] == "REPLAY"
        assert meta["captured_at"] is None and 0 <= meta["replay_frame"] < 12
        assert Image.open(io.BytesIO(base64.b64decode(meta["preview_png"]))).size == (64, 32)
    finally:
        app.dependency_overrides.pop(camera_catalog)
