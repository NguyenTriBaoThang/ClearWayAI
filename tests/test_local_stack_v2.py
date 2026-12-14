"""T108 · local-only lifecycle and package invariants, with no model downloads."""

import hashlib
import json
import logging
import os
import sqlite3
import zipfile
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from apps.api.src import database, local_state, observability
from apps.api.src.main import app
from scripts import local_stack, package_release


def provision(root, mode, monkeypatch):
    monkeypatch.setenv("CLEARWAY_LOCAL_PROFILE", mode)
    monkeypatch.setenv("SAFETY_MODE", mode)
    monkeypatch.setenv("CLEARWAY_LOCAL_STATE", str(root))
    return database.open_database()


def test_profile_migration_backup_and_recovery(tmp_path, monkeypatch):
    manager = provision(tmp_path, "REPLAY", monkeypatch)
    path = tmp_path / "REPLAY" / "synthetic.sqlite3"
    seeded = manager.get_simulation(local_state.FIXTURE)
    with closing(sqlite3.connect(path)) as conn:
        local_state.migrate(conn, "REPLAY")
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM simulation_snapshots").fetchone() == (3,)
    assert database.open_database().get_simulation(local_state.FIXTURE) == seeded
    copy = tmp_path / "backup.sqlite3"
    local_state.copy_fixture(path, copy, "REPLAY")
    with pytest.raises(FileExistsError):
        local_state.copy_fixture(path, copy, "REPLAY")
    with pytest.raises(ValueError):
        local_state.copy_fixture(copy, tmp_path / "wrong-profile.sqlite3", "SIMULATION")
    restored = tmp_path / "second" / "REPLAY" / path.name
    local_state.copy_fixture(copy, restored, "REPLAY")
    assert (
        provision(tmp_path / "second", "REPLAY", monkeypatch).get_simulation(local_state.FIXTURE)
        == seeded
    )
    assert provision(tmp_path, "OBSERVE", monkeypatch).db_path != manager.db_path


def test_bad_schema_and_unmanaged_db_are_never_reset(tmp_path, monkeypatch):
    path = tmp_path / "OBSERVE" / "synthetic.sqlite3"
    path.parent.mkdir()
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("CREATE TABLE unrelated(id INTEGER)")
    original = path.read_bytes()
    with pytest.raises(ValueError):
        provision(tmp_path, "OBSERVE", monkeypatch)
    assert path.read_bytes() == original
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("PRAGMA user_version=99")
    with pytest.raises(ValueError):
        database.open_database()
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (99,)


def test_liveness_separate_from_readiness_metrics_and_sanitized_logs(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("CLEARWAY_DISPATCH_JOURNAL", str(tmp_path / "journal.sqlite3"))
    caplog.set_level(logging.INFO, logger="clearway.operations")
    with TestClient(app) as client:
        assert client.get("/ready").status_code == 200
        assert (
            client.get(
                "/missing-private-id?key=private-query", headers={"Authorization": "private-header"}
            ).status_code
            == 404
        )
        lines = client.get("/metrics").text
        assert 'clearway_http_requests_total{status="4xx"}' in lines
        assert "clearway_http_duration_seconds_sum" in lines
        db = provision(tmp_path, "SIMULATION", monkeypatch)
        monkeypatch.setattr(observability, "db", db)
        assert client.get("/ready").status_code == 200
        os.unlink(db.db_path)
        assert client.get("/ready").status_code == 503
        assert not os.path.exists(db.db_path)
        assert client.get("/health").status_code == 200
    assert TestClient(app).get("/ready").status_code == 503
    events = [
        json.loads(record.message)
        for record in caplog.records
        if record.name == "clearway.operations"
    ]
    assert any(e["route"] == "unmatched" and e["status"] == 404 for e in events)
    for secret in ("missing-private-id", "private-query", "private-header"):
        assert secret not in json.dumps(events)


def test_credentials_not_inherited(monkeypatch, tmp_path):
    monkeypatch.setattr(os, "environ", dict(os.environ))
    os.environ.update(
        CLEARWAY_DEMO_OPERATOR_KEY="untrusted",
        V2_CAMERA_INGESTION_ENABLED="true",
        CLEARWAY_SHADOW_APPROVAL_FILE="untrusted",
    )
    local_stack.configure("OBSERVE", tmp_path)
    assert os.environ["CLEARWAY_DEMO_OPERATOR_KEY"] == ""
    assert os.environ["CLEARWAY_SHADOW_APPROVAL_FILE"] == ""
    assert os.environ["V2_CAMERA_INGESTION_ENABLED"] == "false"
    with pytest.raises(ValueError):
        local_stack.configure("REPLAY", tmp_path, operator=True)


def test_model_checksum_rejects_modified_and_missing_file(tmp_path):
    path = tmp_path / "detector.pt"
    entry = {"size_bytes": 4, "sha256": hashlib.sha256(b"demo").hexdigest()}
    with pytest.raises(ValueError):
        local_stack.verify_model(path, entry)
    path.write_bytes(b"demo")
    local_stack.verify_model(path, entry)
    path.write_bytes(b"edit")
    with pytest.raises(ValueError):
        local_stack.verify_model(path, entry)


def test_portable_archive_is_reproducible_and_rejects_unexpected_files(tmp_path):
    path = tmp_path / "demo.zip"
    digest = package_release.offline_demo(path)
    assert package_release.offline_demo(tmp_path / "another.zip") == digest
    with zipfile.ZipFile(path, "a") as archive:
        assert set(archive.namelist()) == {
            *package_release.DEMO_FILES,
            "README.txt",
            "LICENSE",
            "SHA256SUMS",
        }
        archive.writestr("unexpected.txt", "external")
    with pytest.raises(ValueError):
        package_release.offline_demo(path, verify_only=True)
