"""Versioned synthetic V1 state for the isolated local profiles."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from apps.api.src.schemas import TelemetrySnapshotSchema

PROFILES = ("OBSERVE", "SIMULATION", "REPLAY")
VERSION = 1
FIXTURE = "clearway-local-v1"


def validate(conn: sqlite3.Connection, profile: str) -> None:
    """Reject incompatible schemas and foreign data instead of resetting them."""
    if profile not in PROFILES or conn.execute("PRAGMA user_version").fetchone()[0] != VERSION:
        raise ValueError("Unsupported local schema or profile")
    row = conn.execute(
        "SELECT metadata_json FROM simulations WHERE simulation_id=?", (FIXTURE,)
    ).fetchone()
    expected = {"mode": profile, "source": "DEMO_FIXTURE", "version": VERSION}
    if not row or json.loads(row[0]) != expected:
        raise ValueError("Wrong fixture profile")
    count = conn.execute(
        "SELECT COUNT(*) FROM simulation_snapshots WHERE simulation_id=?", (FIXTURE,)
    ).fetchone()[0]
    if count != 3:
        raise ValueError("Incomplete local replay")


def migrate(conn: sqlite3.Connection, profile: str) -> None:
    """Apply the v0 → v1 migration once, after creating the standard V1 tables."""
    if profile not in PROFILES:
        raise ValueError("Unknown profile")
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] == 0:
            if conn.execute("SELECT 1 FROM simulations LIMIT 1").fetchone():
                raise ValueError("Refusing to adopt an existing database")
            start = datetime.now(timezone.utc)
            metadata = json.dumps({"mode": profile, "source": "DEMO_FIXTURE", "version": 1})
            conn.execute(
                """INSERT INTO simulations
                (simulation_id,name,scenario_id,status,started_at,stopped_at,total_steps,metadata_json)
                VALUES (?,?,?,?,?,?,?,?)""",
                (
                    FIXTURE,
                    "Synthetic offline replay",
                    "normal",
                    "STOPPED",
                    start.isoformat(),
                    (start + timedelta(seconds=2)).isoformat(),
                    3,
                    metadata,
                ),
            )
            for tick in range(3):
                sample = TelemetrySnapshotSchema(
                    intersection_id="fixture-a",
                    timestamp=start + timedelta(seconds=tick),
                    sim_time_sec=tick,
                    provenance="DEMO_FIXTURE",
                )
                conn.execute(
                    """INSERT INTO simulation_snapshots
                    (simulation_id,sim_time_sec,timestamp,snapshot_json) VALUES (?,?,?,?)""",
                    (FIXTURE, tick, sample.timestamp.isoformat(), sample.model_dump_json()),
                )
            conn.execute("PRAGMA user_version=1")
        validate(conn, profile)


def copy_fixture(source: Path, destination: Path, profile: str) -> None:
    """Create a consistent SQLite copy. Never replace an existing DB or open a journal."""
    if not source.is_file():
        raise FileNotFoundError("Missing source database")
    with closing(
        sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
    ) as src:
        validate(src, profile)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.touch(exist_ok=False)
        try:
            with closing(sqlite3.connect(destination)) as dst:
                src.backup(dst)
                if dst.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    raise ValueError("Integrity check failed")
                validate(dst, profile)
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
