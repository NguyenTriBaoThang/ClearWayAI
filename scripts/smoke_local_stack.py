"""Post-install smoke test. All state, credentials and listeners are local and temporary."""

import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path

import httpx

from scripts.local_stack import PROFILES, ROOT, emit

CLI = [sys.executable, "-m", "scripts.local_stack"]


@contextmanager
def running(state: Path, profile: str):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    cmd = [*CLI, "serve", "--profile", profile, "--state", str(state), "--port", str(port)]
    with (
        tempfile.TemporaryFile() as log,
        httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=5) as client,
    ):
        child = subprocess.Popen(
            cmd,
            cwd=ROOT,
            stdout=log,
            stderr=log,
            env={
                **os.environ,
                "SIMULATION_ONLY": "false",
                "V2_CAMERA_INGESTION_ENABLED": "true",
                "CLEARWAY_DEMO_OPERATOR_KEY": "smoke-inherited-value",
                "PYTHONUTF8": "1",
            },
        )
        try:
            deadline = time.monotonic() + 90
            while child.poll() is None and time.monotonic() < deadline:
                try:
                    health = client.get("/health")
                    if health.status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.2)
            else:
                log.seek(0)
                raise RuntimeError(
                    f"{profile} did not start: {log.read().decode(errors='replace')[-800:]}"
                )
            ready = client.get("/ready").raise_for_status().json()
            assert ready["mode"] == profile and ready["ready"]
            status = client.get("/api/v1/system/status").raise_for_status().json()
            assert status["mode"] == profile and status["simulation_only"]
            assert status["public_signal_control_permitted"] is False
            assert (
                client.get("/api/v2/shadow/status").raise_for_status().json()["pilot"]
                == "BLOCKED_EXTERNAL"
            )
            assert client.get("/unmatched-smoke-id?key=smoke-private-value").status_code == 404
            assert "clearway_http_requests_total" in client.get("/metrics").raise_for_status().text
            yield client
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
        log.seek(0)
        raw = log.read().decode(errors="replace")
        assert all(
            value not in raw
            for value in ("smoke-private-value", "smoke-inherited-value", "unmatched-smoke-id")
        )
        assert any(
            json.loads(line).get("event") == "http"
            for line in raw.splitlines()
            if line.startswith("{")
        )


def smoke(state: Path):
    fixture = "/api/v1/simulations/clearway-local-v1"
    for profile in PROFILES:
        with running(state, profile) as client:
            info = client.get(fixture).raise_for_status().json()
            assert info["metadata"]["mode"] == profile
            if profile == "REPLAY":
                replay = client.post(fixture + "/replay/load", json={}).raise_for_status().json()
                assert replay["snapshot_count"] == 3
            created = client.post("/api/v1/simulations", json={})
            if profile == "SIMULATION":
                assert created.status_code == 201
                identifier = created.json()["simulation_id"]
            else:
                assert created.status_code == 403
        emit("smoke_pass", mode=profile, source="DEMO_FIXTURE")

    with running(state, "SIMULATION") as client:
        assert client.get("/api/v1/simulations/" + identifier).status_code == 200
    backup = state / "copy.sqlite3"
    for action, folder in (("backup", state), ("restore", state / "restored")):
        subprocess.run(
            [*CLI, action, "--profile", "SIMULATION", "--state", str(folder), str(backup)],
            cwd=ROOT,
            check=True,
        )
    with running(state / "restored", "SIMULATION") as client:
        assert client.get("/api/v1/simulations/" + identifier).status_code == 200
    with closing(sqlite3.connect(state / "REPLAY" / "synthetic.sqlite3")) as conn:
        conn.execute("PRAGMA user_version=999")
    failure = subprocess.run(
        [*CLI, "serve", "--profile", "REPLAY", "--state", str(state)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=90,
    )
    assert failure.returncode != 0 and '"command_failed"' in failure.stdout
    emit("restart_restore_startup_error_pass", source="DEMO_FIXTURE")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O so validation assertions are enabled")
    with tempfile.TemporaryDirectory(prefix="clearway-smoke-") as folder:
        smoke(Path(folder))
