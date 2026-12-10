import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from data.cameras.generate_fixture import replay_bytes
from data.scripts.audit_camera_sources import DOCUMENTS, REGISTRY, audit_registry, check_documents


def test_registry_resolves_offline_and_preserves_candidate_provenance(monkeypatch):
    def unexpected_request(*args, **kwargs):
        pytest.fail("Offline audit attempted HTTP")

    monkeypatch.setattr(httpx.Client, "send", unexpected_request)
    records = json.loads(REGISTRY.read_text(encoding="utf-8"))["sources"]
    results = {record["source_id"]: record for record in audit_registry()}
    assert len(records) == len(results) == 3
    for entry in records:
        result = results[entry["id"]]
        assert result["selected_source_id"] == "clearway-road-replay"
        assert result["mode"] == "DEMO_FIXTURE" and not result["media_request_sent"]
        assert result["freshness_seconds"] is result["http_status"] is result["observed_at"] is None
        if entry["source_type"] == "PORTAL_REFERENCE":
            manifest = json.loads((REGISTRY.parents[2] / entry["provenance"]).read_text())
            assert entry["id"] == manifest["location"]["camera_id"]
            assert [entry["lat"], entry["lon"]] == manifest["location"]["gps_coordinates"]
            assert result["rights_status"] == "BLOCKED_EXTERNAL"


def test_bundled_video_has_reproducible_frames():
    clip = REGISTRY.with_name("traffic_replay.y4m").read_bytes()
    assert clip == replay_bytes()
    header, data = clip.split(b"\n", 1)
    assert header == b"YUV4MPEG2 W64 H32 F6:1 Ip A1:1 C420jpeg"
    frame_size = 6 + 64 * 32 * 3 // 2
    assert len(data) == 12 * frame_size
    frames = [data[i : i + frame_size] for i in range(0, len(data), frame_size)]
    assert all(f.startswith(b"FRAME\n") for f in frames)
    assert len(set(frames)) == 12


@pytest.mark.parametrize(
    ("index", "key", "value", "error"),
    [
        (0, "rights_status", "AUTHORIZED", ValidationError),
        (0, "allowed_poll_interval", 20, ValidationError),
        (0, "fallback_id", "missing", ValueError),
        (0, "fallback_id", "CAM_ITS_HCMC_0522", ValueError),
        (1, "id", "CAM_ITS_HCMC_0104", ValueError),
        (2, "source_url", "../elsewhere.y4m", ValidationError),
        (2, "sha256", "0" * 64, ValueError),
    ],
)
def test_registry_rejects_invalid_rights_or_fallback(tmp_path: Path, index, key, value, error):
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    registry["sources"][index][key] = value
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(registry), encoding="utf-8")
    (tmp_path / "traffic_replay.y4m").write_bytes(replay_bytes())
    with pytest.raises(error):
        audit_registry(path)


@pytest.mark.parametrize("status", [200, 302, 403, 429])
def test_mock_document_headers_are_bounded_and_redacted(status):
    requests = []

    def respond(request):
        requests.append((request.method, str(request.url)))
        return httpx.Response(
            status,
            headers={
                "Content-Type": "text/html; private=sentinel",
                "Location": "https://example.invalid/sentinel",
                "Set-Cookie": "sentinel",
            },
            content=b"sentinel",
        )

    with httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=True) as client:
        evidence = check_documents(client)
    assert requests == [("HEAD", url) for url in DOCUMENTS]
    assert "sentinel" not in json.dumps(evidence)
    for record in evidence:
        assert record["http_status"] == status and record["content_type"] == "text/html"
        assert record["error"] == (None if status == 200 else "HTTP_ERROR")
        assert record["checked_at"] and record["freshness_seconds"] is None


def test_mock_timeout_has_no_observation():
    def timeout(request):
        raise httpx.ReadTimeout("sensitive detail", request=request)

    with httpx.Client(transport=httpx.MockTransport(timeout)) as client:
        evidence = check_documents(client)
    assert "sensitive detail" not in json.dumps(evidence)
    assert all(r["http_status"] is None and r["error"] == "ReadTimeout" for r in evidence)
