"""Cross-check V2 documentation with local API, simulator and review bundle."""

import hashlib
import json
import re
import zipfile
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from apps.api.src.main import app
from apps.api.src.routers.cameras import camera_catalog
from scripts import package_release as release

ROOT = Path(__file__).resolve().parents[1]


def test_v2_reference_matches_registered_operations_and_actions():
    reference = (ROOT / "docs/v2/api.md").read_text(encoding="utf8")
    documented = re.findall(r"^\| (GET|POST) (/[\w{}/-]+) \|", reference, re.M)
    paths = app.openapi()["paths"]
    actual = {
        (method.upper(), path.removeprefix("/api/v2"))
        for path, ops in paths.items()
        if path.startswith("/api/v2/")
        for method in ops
    }
    assert actual == set(documented)
    assert len(documented) == len(actual)
    params = paths["/api/v2/dispatch/console/missions/{mission_id}/{action}"]["post"]["parameters"]
    actions = next(p["schema"]["enum"] for p in params if p["name"] == "action")
    assert all(f" {action}" in reference for action in actions)


def test_replay_only_catalog_and_unsigned_console(monkeypatch):
    from apps.api.src.routers import cameras

    monkeypatch.delenv("CLEARWAY_DEMO_OPERATOR_KEY", raising=False)
    catalog = cameras.Catalog(cameras.CameraPolicy(), [])
    app.dependency_overrides[camera_catalog] = lambda: catalog
    try:
        client = TestClient(app)
        sources = client.get("/api/v2/cameras").json()
        assert {s["id"] for s in sources if s["rights_status"] == "BLOCKED_EXTERNAL"} == {
            "CAM_ITS_HCMC_0104",
            "CAM_ITS_HCMC_0522",
        }
        assert set(catalog.streams) == {"clearway-road-replay"}
        assert client.get("/api/v2/cameras/CAM_ITS_HCMC_0104/observation").status_code == 403
        base = "/api/v2/dispatch/console"
        assert client.get(base + "?mode=OBSERVE").json()["operator_configured"] is False
        assert client.get(base + "?mode=LIVE").status_code == 422
        assert client.get(base + "/missions/example").status_code == 503
    finally:
        app.dependency_overrides.pop(camera_catalog, None)


def test_ci_keeps_external_ingestion_disabled():
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_bytes())
    assert workflow["env"]["V2_CAMERA_INGESTION_ENABLED"] == "false"
    assert workflow["env"]["CAMERA_GRANTS_FILE"] == ""
    assert workflow["env"]["SIMULATION_ONLY"] == "true"
    assert not workflow["env"]["CLEARWAY_DEMO_OPERATOR_KEY"]


def test_proposal_archive_checksums_and_tamper_detection(tmp_path, monkeypatch):
    entries = release.verify_deliverables()
    output = tmp_path / "manifest.json"
    archive = tmp_path / "review.zip"
    manifest = release.generate_release_manifest(entries, output)
    release.create_distribution_zip(archive, entries)
    with zipfile.ZipFile(archive) as bundle:
        assert len(bundle.namelist()) == manifest["deliverables_count"]
        for path, metadata in entries.items():
            data = bundle.read("ClearWayAI-v0.2.0/" + path)
            assert hashlib.sha256(data).hexdigest() == metadata["sha256"]
            assert len(data) == metadata["size_bytes"]
    monkeypatch.setattr(
        "sys.argv", ["package_release.py", "--verify-only", "--manifest-output", str(output)]
    )
    release.main()
    manifest["files"]["README.md"]["sha256"] = "incorrect"
    output.write_text(json.dumps(manifest), encoding="utf8")
    with pytest.raises(SystemExit, match="Manifest differs"):
        release.main()
