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


def test_wall_catalog_and_roi_preview_do_not_publish_grants_or_change_active_regions():
    approved = grant(
        public_lat=10.77, public_lon=106.68, public_page="https://reviewed.example/about"
    )
    catalog = Catalog(CameraPolicy(hosts=POLICY.hosts), [approved])
    app.dependency_overrides[camera_catalog] = lambda: catalog
    try:
        client = TestClient(app)
        root = "/api/v2/cameras"
        res = client.get(root)
        assert approved.url not in res.text and approved.authorization_ref not in res.text
        sources = {c["id"]: c for c in res.json()}
        assert sources["approved"]["public"] == {
            "lat": 10.77,
            "lon": 106.68,
            "page": "https://reviewed.example/about",
        }
        replay = sources["clearway-road-replay"]
        assert replay["public"] is None
        assert (replay["registered_edge"], replay["registered_direction"]) == (
            "edge_west_to_a",
            "EB",
        )
        assert replay["coverage_status"] == "UNKNOWN"
        ref = next(c for c in sources.values() if c["source_type"] == "PORTAL_REFERENCE")
        assert ref["public"]["page"] and ref["registered_edge"] is None
        base = root + "/clearway-road-replay"
        reviewed = client.get(base + "/observation").json()["coverage"]
        shape = reviewed["geometry"]
        shape["road_surface"][0][0] = 3
        assert (
            client.post(root + "/" + ref["id"] + "/roi-preview?version=1", json=shape).status_code
            == 403
        )
        assert client.post(base + "/roi-preview?version=2", json=shape).status_code == 409
        result = client.post(base + "/roi-preview?version=1", json=shape)
        assert result.status_code == 200
        assert result.json()["annotations"]["road_surface"] == shape["road_surface"]
        assert len(result.json()["annotations"]["pose_boxes"]) >= 2
        assert (
            client.get(base + "/health").json()["coverage"]["geometry"]["road_surface"][0][0] == 0
        )
        for x in (-1, 64, 63):
            shape["road_surface"][0][0] = x
            assert client.post(base + "/roi-preview?version=1", json=shape).status_code == 422
    finally:
        app.dependency_overrides.pop(camera_catalog)


@pytest.mark.parametrize(
    "fields",
    [
        {"public_lat": 10.77},
        {"public_lon": 106.68},
        {"public_page": "https://reviewed.example/media"},
        {"public_page": "https://reviewed.example/page?token=private"},
        {"public_page": "http://reviewed.example/"},
    ],
)
def test_wall_accepts_only_explicit_public_metadata(fields):
    with pytest.raises(ValueError):
        grant(**fields)


def test_monitored_grant_bearer_timeout_and_retry_keep_last_good_frame(monkeypatch):
    from secrets import token_hex

    name = "CLEARWAY_CAMERA_TOKEN_TEST"
    secret = token_hex(32)
    monkeypatch.setenv(name, secret)
    calls = []
    old = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()

    def serve(req):
        assert req.headers["authorization"] == "Bearer " + secret
        assert secret not in str(req.url)
        calls.append(req.method)
        if len(calls) == 1:
            return reply(**{"x-capture-timestamp": datetime.now(timezone.utc).isoformat()})
        if len(calls) == 2:
            raise httpx.ReadTimeout("private details " + secret)
        if len(calls) == 3:
            return reply(429, **{"retry-after": "120"})
        if len(calls) == 4:
            return reply(body=picture("JPEG"), mime="image/jpeg", **{"x-capture-timestamp": old})
        return reply(403)

    camera = stream(serve, bearer_token_env=name)
    first, _ = camera.observe()
    good = first["last_successful_frame"]
    assert good["ingested_at"] == first["ingested_at"]
    assert good["captured_at"] == first["captured_at"]
    for i, (reason, code) in enumerate(
        [("TIMEOUT", None), ("RATE_LIMITED", 429), ("STALE", 200), ("FORBIDDEN", 403)], 2
    ):
        camera.next_read = 0
        meta, preview = camera.observe(True)
        assert meta["status"] == meta["error"] == reason
        assert meta["http_status"] == code
        assert meta["last_successful_frame"] == good and preview is None
        assert meta["checked_at"] >= good["ingested_at"]
        assert meta["freshness"] != "FRESH"
        assert secret not in str(meta) and name not in str(meta)
        if code == 429:
            assert meta["retry_after_s"] >= 119
        assert camera.health()["status"] == reason
        assert camera.observe()[0]["error"] == reason
        assert calls == ["GET"] * i
    assert camera.health()["retry_after_s"] is None


def test_grant_expiry_and_token_removal_disable_cached_previews(monkeypatch):
    token_env = "CLEARWAY_CAMERA_TOKEN_PREVIEW"
    monkeypatch.setenv(token_env, "mock-token")
    calls = []

    def serve(req):
        calls.append(req.method)
        return reply()

    camera = stream(serve, bearer_token_env=token_env, cache_ttl_s=5)
    assert camera.observe(True)[1]
    monkeypatch.delenv(token_env)
    assert camera.health()["error"] == "CREDENTIAL_UNAVAILABLE"
    assert camera.observe(True)[1] is None
    expired = stream(serve, expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    assert expired.observe()[0]["status"] == "GRANT_EXPIRED"
    assert calls == ["GET"]
    with pytest.raises(ValueError):
        grant(bearer_token_env="PATH")


def test_public_health_and_invalid_configuration_never_expose_grant_details(monkeypatch, tmp_path):
    path = tmp_path / "grants.json"
    name = "CLEARWAY_CAMERA_TOKEN_HCMC_TEST"
    reviewed = grant(bearer_token_env=name)
    path.write_text(json.dumps([reviewed.model_dump()]), encoding="utf8")
    monkeypatch.setattr(settings, "CAMERA_GRANTS_FILE", str(path))
    monkeypatch.setattr(settings, "CAMERA_POLICY_JSON", POLICY.model_dump_json())
    monkeypatch.setattr(settings, "V2_CAMERA_INGESTION_ENABLED", True)
    monkeypatch.delenv(name, raising=False)
    _load_catalog.cache_clear()
    try:
        client = TestClient(app)
        root = "/api/v2/cameras"
        response = client.get(root)
        assert response.headers["cache-control"] == "no-store"
        rows = {row["id"]: row for row in response.json()}
        assert rows["approved"]["health"]["error"] == "CREDENTIAL_UNAVAILABLE"
        for suffix in ("", "/approved/health", "/approved/observation"):
            public = client.get(root + suffix).text
            for private in (name, HOST, reviewed.authorization_ref, str(path)):
                assert private not in public
        path.write_text("invalid private grant", encoding="utf8")
        _load_catalog.cache_clear()
        offline = client.get(root)
        assert "invalid private grant" not in offline.text
        assert all(row["configuration_error"] == "REMOTE_CONFIG_INVALID" for row in offline.json())
        assert client.get(root + "/clearway-road-replay/observation").json()["status"] == "OK"
    finally:
        _load_catalog.cache_clear()


def test_sanitized_registry_report_uses_only_reviewed_replay(monkeypatch):
    from scripts.camera_source_report import sample

    def unexpected(*args, **kwargs):
        pytest.fail("Offline report attempted an HTTP request")

    monkeypatch.setattr(httpx.Client, "stream", unexpected)
    report = sample()
    assert report["verified_field_coverage"] is None
    rows = {row["source_id"]: row for row in report["sources"]}
    assert len(rows) == 3
    for key in ("CAM_ITS_HCMC_0104", "CAM_ITS_HCMC_0522"):
        candidate = rows[key]
        assert candidate["status"] == "BLOCKED_EXTERNAL"
        assert candidate["last_successful_frame"] is None
        replay = rows[candidate["fallback_id"]]
        assert replay["source_mode"] == "DEMO_FIXTURE" and replay["status"] == "OK"
        assert replay["captured_at"] is None and replay["freshness"] == "UNKNOWN"
        assert 0 <= replay["last_successful_frame"]["replay_frame"] < 12
    serialized = json.dumps(report)
    assert all(
        key not in serialized
        for key in ("preview_png", "url", "authorization_ref", "token", "boxes")
    )
