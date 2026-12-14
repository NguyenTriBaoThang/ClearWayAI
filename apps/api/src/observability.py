"""Local probes, bounded counters and allowlisted JSON events for the API."""

import json
import logging
import sqlite3
import time
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from apps.api.src import dispatch_runtime
from apps.api.src.config import settings
from apps.api.src.database import db
from apps.api.src.local_state import validate

router = APIRouter(tags=["Health"])
logger = logging.getLogger("clearway.operations")
_lock = Lock()
_counts: Counter[int] = Counter()
_elapsed = 0.0


def event(name: str, **fields) -> None:
    logger.info(
        json.dumps(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "event": name,
                "mode": settings.SAFETY_MODE,
                **fields,
            },
            separators=(",", ":"),
        )
    )


class RequestMetrics:
    """Do not record raw paths, query values, headers, identities or payloads."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        global _elapsed
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        status = 500
        start = time.monotonic()

        async def track(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, track)
        finally:
            elapsed = time.monotonic() - start
            with _lock:
                _counts[status // 100] += 1
                _elapsed += elapsed
            event(
                "http",
                route=getattr(scope.get("route"), "path", "unmatched"),
                status=status,
                elapsed_ms=round(elapsed * 1000, 2),
            )


@router.get("/ready")
def readiness(request: Request):
    last = getattr(request.app.state, "monitor_at", None)
    checks = {
        "monitor": last is not None and time.monotonic() - last < 5,
        "journal": dispatch_runtime.journal is not None,
        "isolation": settings.SIMULATION_ONLY and not settings.V2_REAL_ACTUATOR_ENABLED,
    }
    try:
        if db.db_path == ":memory:":
            db.get_simulation("clearway-local-v1")
        else:
            uri = Path(db.db_path).resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as conn:
                validate(conn, settings.SAFETY_MODE)
        checks["database"] = True
    except (sqlite3.Error, ValueError, TypeError):
        checks["database"] = False
    ok = all(checks.values())
    return JSONResponse(
        {"ready": ok, "mode": settings.SAFETY_MODE, "checks": checks},
        status_code=200 if ok else 503,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/metrics", response_class=Response)
def metrics():
    with _lock:
        lines = ["# TYPE clearway_http_requests_total counter"]
        for code in range(1, 6):
            lines.append(f'clearway_http_requests_total{{status="{code}xx"}} {_counts[code]}')
        lines.extend(
            [
                "# TYPE clearway_http_duration_seconds summary",
                f"clearway_http_duration_seconds_sum {_elapsed:.6f}",
                f"clearway_http_duration_seconds_count {sum(_counts.values())}",
            ]
        )
    return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")
