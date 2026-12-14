"""Crash-consistent snapshots of isolated dispatch operations, one API process per DB."""

import hashlib
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from controller.mission.dispatch_mission import DispatchMissionV2
from controller.routing.gis_router import SoftRouteReservation
from controller.routing.traffic_route import EdgeTraffic


class Checkpoint(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    graph: str
    mission: DispatchMissionV2
    reservation: SoftRouteReservation | None
    gate_started: float | None


Checkpoint.model_rebuild(_types_namespace={"EdgeTraffic": EdgeTraffic})


class MissionJournal:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    @classmethod
    @contextmanager
    def open(cls, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, timeout=1, check_same_thread=False)
        try:
            # No competing worker may reconstruct a second, divergent in-memory planner.
            db.execute("PRAGMA locking_mode=EXCLUSIVE")
            db.execute("PRAGMA synchronous=FULL")
            with db:
                db.execute("BEGIN EXCLUSIVE")
                db.execute("""CREATE TABLE IF NOT EXISTS journal (
                    offset INTEGER PRIMARY KEY, mission TEXT NOT NULL,
                    body BLOB NOT NULL, digest BLOB NOT NULL)""")
                db.execute("CREATE INDEX IF NOT EXISTS by_mission ON journal(mission, offset)")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS bench_stop (id INTEGER PRIMARY KEY CHECK(id=1))"
                )
            yield cls(db)
        finally:
            db.close()

    def stopped(self):
        return self.db.execute("SELECT 1 FROM bench_stop").fetchone() is not None

    def stop_bench(self, stopped: bool):
        with self.db:
            if stopped:
                self.db.execute("INSERT OR IGNORE INTO bench_stop VALUES (1)")
            else:
                self.db.execute("DELETE FROM bench_stop")

    def commit(self, snapshot: Checkpoint):
        body = snapshot.model_dump_json().encode()
        mid = snapshot.mission.mission_id
        digest = hashlib.sha256(body).digest()
        with self.db:
            last = self.db.execute(
                "SELECT digest FROM journal WHERE mission=? ORDER BY offset DESC LIMIT 1", (mid,)
            ).fetchone()
            if last != (digest,):
                self.db.execute(
                    "INSERT INTO journal(mission,body,digest) VALUES(?,?,?)", (mid, body, digest)
                )

    def latest(self, graph: str):
        for mid, body, digest in self.db.execute(
            """SELECT mission, body, digest FROM journal
               WHERE offset IN (SELECT max(offset) FROM journal GROUP BY mission) ORDER BY offset"""
        ):
            if hashlib.sha256(body).digest() != digest:
                raise ValueError("Damaged dispatch checkpoint")
            entry = Checkpoint.model_validate_json(body)
            m, lock = entry.mission, entry.reservation
            if (
                entry.graph != graph
                or m.mission_id != mid
                or m.real_actuator_permitted
                or m.mode not in {"SIMULATION", "DEMO_FIXTURE"}
                or m.source != "SIMULATED_DISPATCH"
                or (lock and lock.mission_id != mid)
            ):
                raise ValueError("Incompatible dispatch checkpoint")
            yield entry
