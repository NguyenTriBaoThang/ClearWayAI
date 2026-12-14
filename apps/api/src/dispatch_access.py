"""Single-process demo operator credentials and server-owned runtime capabilities."""

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
from collections import deque
from threading import Lock

from fastapi import HTTPException, Request

from apps.api.src.config import settings

log = logging.getLogger("clearway.dispatch.access")


def simulation_control_allowed() -> bool:
    return (
        settings.SAFETY_MODE == "SIMULATION"
        and settings.SIMULATION_ONLY
        and not settings.V2_REAL_ACTUATOR_ENABLED
    )


def shadow_read_allowed() -> bool:
    return settings.SAFETY_MODE == "OBSERVE" and not settings.V2_REAL_ACTUATOR_ENABLED


def require_simulation():
    if not simulation_control_allowed():
        raise HTTPException(403, "The server has no simulation control capability in this mode")


def signature(key, boot, method, path, body, stamp, nonce, idempotency=""):
    message = json.dumps(
        [boot, method, path, hashlib.sha256(body).hexdigest(), stamp, nonce, idempotency],
        separators=(",", ":"),
    ).encode()
    return hmac.digest(key.encode(), message, "sha256").hex()


class OperatorAccess:
    window = 30
    limit = 120

    def __init__(self, key_env="CLEARWAY_DEMO_OPERATOR_KEY"):
        self.key_env = key_env
        self.boot = secrets.token_hex(16)
        self.lock = Lock()
        self.used: dict[str, float] = {}
        self.last_wall_time = 0.0
        self.requests: deque[float] = deque()
        self.cancel_requests: deque[float] = deque()
        self.audit: deque[dict] = deque(maxlen=256)

    def verify(self, request, body):
        self.verify_fields(request.method, request.url.path, request.headers, body)

    def verify_fields(self, method: str, path: str, headers, body: bytes):
        key = os.getenv(self.key_env, "")
        if len(key.encode()) < 32:
            raise HTTPException(503, "Operator credential is not configured")
        h = headers
        stamp = h.get("x-dispatch-time", "")
        nonce = h.get("x-dispatch-nonce", "")
        mac = h.get("x-dispatch-signature", "")
        now = time.time()
        if not (
            re.fullmatch(r"[0-9]{1,12}", stamp)
            and re.fullmatch(r"[0-9a-f]{32}", nonce)
            and re.fullmatch(r"[0-9a-f]{64}", mac)
            and 0 <= now - int(stamp) < self.window
        ):
            raise HTTPException(401, "Missing, malformed or stale operator credentials")
        expected = signature(
            key,
            self.boot,
            method,
            path,
            body,
            stamp,
            nonce,
            h.get("idempotency-key", ""),
        )
        if not hmac.compare_digest(expected, mac):
            raise HTTPException(401, "Invalid operator signature")
        with self.lock:
            now = time.time()
            if now < self.last_wall_time or not 0 <= now - int(stamp) < self.window:
                raise HTTPException(401, "Operator clock outside the accepted window")
            self.last_wall_time = now
            tick = time.monotonic()
            self.used = {n: end for n, end in self.used.items() if end > now}
            requests = self.cancel_requests if path.endswith("/cancel") else self.requests
            while requests and requests[0] <= tick - self.window:
                requests.popleft()
            if nonce in self.used:
                raise HTTPException(409, "Operator request already used")
            if len(requests) >= self.limit:
                raise HTTPException(429, "Operator request rate exceeded")
            self.used[nonce] = int(stamp) + self.window
            requests.append(tick)


access = OperatorAccess()


async def require_operator(request: Request):
    route = request.scope["route"].path
    decision = "authorized"
    try:
        access.verify(request, await request.body())
        if request.method != "GET":
            require_simulation()
    except HTTPException as exc:
        decision = f"denied_{exc.status_code}"
        log.warning(
            "dispatch_access route=%s mode=%s status=%s",
            route,
            settings.SAFETY_MODE,
            exc.status_code,
        )
        raise
    finally:
        with access.lock:
            access.audit.append(
                {
                    "at": time.time(),
                    "route": route,
                    "method": request.method,
                    "mission_id": request.path_params.get("mission_id"),
                    "decision": decision,
                    "mode": settings.SAFETY_MODE,
                }
            )
    log.info(
        "dispatch_access role=operator method=%s route=%s mission=%s mode=%s status=authorized",
        request.method,
        route,
        request.path_params.get("mission_id", "-"),
        settings.SAFETY_MODE,
    )
