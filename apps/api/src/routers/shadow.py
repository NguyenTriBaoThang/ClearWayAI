"""Observation-only API. No feed or operator-supplied data enters dispatch."""

import asyncio
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager
from threading import Lock
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from apps.api.src.dispatch_access import OperatorAccess
from apps.api.src.shadow_pilot import Kind, Pilot, Sample, SourceError, now_ms

authority = OperatorAccess("CLEARWAY_SHADOW_OPERATOR_KEY")
pilot = Pilot()
audit: deque[tuple[float, dict]] = deque(maxlen=256)
audit_lock = Lock()
RETENTION_S = 3600


def purge():
    with audit_lock:
        cutoff = time.monotonic() - RETENTION_S
        while audit and audit[0][0] <= cutoff:
            audit.popleft()


@asynccontextmanager
async def lifespan(app):
    async def cleanup():
        while True:
            await asyncio.sleep(60)
            purge()

    task = asyncio.create_task(cleanup())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def record(request: Request, response: Response):
    started = time.monotonic()
    event = {"id": secrets.token_hex(12), "at_ms": now_ms(), "route": request.scope["route"].path}
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Request-ID"] = event["id"]
    purge()
    try:
        if request.url.query or await request.body():
            raise HTTPException(400, "No query or body permitted")
        yield
        event["result"] = getattr(request.state, "outcome", "OK")
    except HTTPException as exc:
        exc.headers = {"Cache-Control": "no-store", "X-Request-ID": event["id"]}
        event["result"] = getattr(request.state, "outcome", f"DENIED_{exc.status_code}")
        raise
    finally:
        event.setdefault("result", "REJECTED")
        with audit_lock:
            end = time.monotonic()
            event["duration_ms"] = round((end - started) * 1000)
            audit.append((end, event))


def verify(request: Request):
    authority.verify(request, b"")


router = APIRouter(
    prefix="/api/v2/shadow",
    tags=["Shadow pilot"],
    dependencies=[Depends(record)],
    lifespan=lifespan,
)


@router.get("/status")
def status():
    return {"instance_id": authority.boot, "read_only": True, **pilot.status()}


@router.get("/audit", dependencies=[Depends(verify)])
def events():
    with audit_lock:
        return {"events": [event for _, event in audit]}


class SampleResponse(BaseModel):
    status: Literal["MOCK", "CONNECTED"]
    sample: Sample


@router.get("/{kind}/sample", dependencies=[Depends(verify)])
def sample(kind: Kind, request: Request) -> SampleResponse:
    try:
        result = pilot.read(kind)
    except SourceError as exc:
        request.state.outcome = f"{kind}/{exc.reason}"
        code = 429 if exc.reason in ("POLL_INTERVAL", "RATE_LIMITED") else 403
        if exc.reason in {
            "OFFLINE",
            "TIMEOUT",
            "HTTP_REJECTED",
            "INVALID_SAMPLE",
            "INVALID_TYPE",
            "INVALID_TIME",
            "INVALID_ENCODING",
            "TOO_LARGE",
            "SCOPE_MISMATCH",
            "FIXTURE_REJECTED",
            "UNVERIFIED_TRANSPORT",
        }:
            code = 502
        raise HTTPException(code, exc.reason) from None
    request.state.outcome = f"{kind}/{result['status']}"
    return SampleResponse(**result)
