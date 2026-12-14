"""One-way aggregate feeds for a supervised observation session."""

from __future__ import annotations

import hashlib
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal, get_args

import httpx
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from apps.api.src.camera_providers import CameraPolicy, PinnedReader, SourceError
from apps.api.src.dispatch_access import shadow_read_allowed

Kind = Literal["camera", "phase", "gps"]
Alias = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
Timestamp = Annotated[int, Field(ge=1_000_000_000_000, lt=10_000_000_000_000)]


class Contract(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False, hide_input_in_errors=True
    )


class Observation(Contract):
    version: Literal["shadow.v1"]
    provenance: Literal["LIVE", "FIXTURE"]
    source_id: Alias
    scope: Alias  # reviewed ROI, movement or rotating vehicle alias
    captured_ms: Timestamp


class Camera(Observation):
    kind: Literal["camera"]
    vehicles: int = Field(ge=0, le=10000)
    occupancy: float = Field(ge=0, le=1)


class Phase(Observation):
    kind: Literal["phase"]
    program: Alias
    indication: Literal["RED", "AMBER", "GREEN", "ALL_RED"]


class GPS(Observation):
    kind: Literal["gps"]
    edge: Alias
    progress_m: float = Field(ge=0, le=100000)
    speed_mps: float = Field(ge=0, le=100)


Sample = Annotated[Camera | Phase | GPS, Field(discriminator="kind")]
samples = TypeAdapter(Sample)


class Feed(Contract):
    kind: Kind
    source_id: Alias
    scope: Alias
    authorization_ref: Alias
    url: str = Field(
        repr=False, pattern=r"^https://[a-zA-Z0-9.-]+/[a-zA-Z0-9_/-]+$", max_length=512
    )
    bearer_token_env: str = Field(pattern=r"^CLEARWAY_SHADOW_TOKEN_[A-Z0-9_]{1,64}$")
    poll_s: int = Field(ge=1, le=3600)
    fresh_s: int = Field(ge=1, le=60)
    expires_ms: Timestamp

    @property
    def expires_at(self):
        return datetime.fromtimestamp(self.expires_ms / 1000, timezone.utc)


class Approval(Contract):
    decision: Literal["APPROVED_OBSERVATION_ONLY"]
    approval_ref: Alias
    operator: Alias
    reviewer: Alias
    review_ref: Alias
    starts_ms: Timestamp
    ends_ms: Timestamp
    hosts: dict[str, str]
    feeds: list[Feed] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def validate_session(self):
        if (
            self.operator.casefold() == self.reviewer.casefold()
            or self.starts_ms >= self.ends_ms
            or any(feed.expires_ms < self.ends_ms for feed in self.feeds)
            or len({f.kind for f in self.feeds}) != len(self.feeds)
            or len({f.bearer_token_env for f in self.feeds}) != len(self.feeds)
        ):
            raise ValueError("Invalid observation scope or review")
        return self


class AggregateReader(PinnedReader[Sample]):
    def __init__(self, config: Approval, feed: Feed, transport: httpx.BaseTransport | None):
        if feed not in config.feeds:
            raise SourceError("NO_GRANT")
        self.config = config
        policy = CameraPolicy(hosts=config.hosts, max_bytes=8192, timeout_s=3)
        super().__init__(feed, policy, transport)

    def authorization(self):
        if approval() != self.config:
            raise SourceError("GRANT_CHANGED")
        return super().authorization()

    def decode(self, response, chunks) -> Sample:
        if self.transport is None:
            # No positive health from a canned response without a TLS connection.
            stream = response.extensions.get("network_stream")
            tls = stream.get_extra_info("ssl_object") if stream else None
            if not tls or not tls.getpeercert():
                raise SourceError("UNVERIFIED_TRANSPORT")
        if (
            response.headers.get("content-type", "").split(";")[0].strip().lower()
            != "application/json"
        ):
            raise SourceError("INVALID_TYPE")
        try:
            return samples.validate_json(b"".join(chunks))
        except ValueError:
            raise SourceError("INVALID_SAMPLE") from None


def now_ms():
    return time.time_ns() // 1_000_000


def approval() -> Approval:
    if not shadow_read_allowed():
        raise SourceError("OBSERVE_REQUIRED")
    path = os.getenv("CLEARWAY_SHADOW_APPROVAL_FILE")
    if not path:
        raise SourceError("NO_APPROVAL")
    try:
        config = Approval.model_validate_json(Path(path).read_bytes())
    except (OSError, ValueError):
        raise SourceError("INVALID_APPROVAL") from None
    if not config.starts_ms <= now_ms() < config.ends_ms:
        raise SourceError("OUTSIDE_WINDOW")
    return config


class Pilot:
    """Single-worker pilot. Retain only bounded health metadata, never samples."""

    def __init__(self, transport: httpx.BaseTransport | None = None):
        self.transport = transport
        self.lock = Lock()
        self.last: dict[Kind, tuple[bytes, dict]] = {}
        self.next_poll: dict[Kind, float] = {}

    def reader(self, config: Approval, feed: Feed):
        try:
            reader = AggregateReader(config, feed, self.transport)
        except ValueError:
            raise SourceError("INVALID_ORIGIN") from None
        # Invalidate positive health when the deployment file or token changes.
        fingerprint = hashlib.sha256(config.model_dump_json().encode())
        fingerprint.update(reader.authorization()["Authorization"].encode())
        return reader, fingerprint.digest()

    def health(self, config: Approval, feed: Feed):
        try:
            _, fingerprint = self.reader(config, feed)
        except SourceError as exc:
            self.last.pop(feed.kind, None)
            return {"status": "BLOCKED_EXTERNAL", "reason": exc.reason}
        previous = self.last.get(feed.kind)
        if not previous or previous[0] != fingerprint:
            self.last.pop(feed.kind, None)
            return {"status": "UNCHECKED"}
        _, result = previous
        captured = result.get("captured_ms")
        if captured and not 0 <= now_ms() - captured < feed.fresh_s * 1000:
            self.last.pop(feed.kind, None)
            return {"status": "STALE"}
        return result

    def status(self):
        with self.lock:
            providers = {
                kind: {"status": "BLOCKED_EXTERNAL", "reason": "NO_GRANT"}
                for kind in get_args(Kind)
            }
            try:
                config = approval()
            except SourceError as exc:
                self.last.clear()
                return {"pilot": "BLOCKED_EXTERNAL", "reason": exc.reason, "providers": providers}
            for feed in config.feeds:
                providers[feed.kind] = self.health(config, feed)
            active = all(providers[f.kind]["status"] == "CONNECTED" for f in config.feeds)
            return {"pilot": "OBSERVING" if active else "BLOCKED_EXTERNAL", "providers": providers}

    def read(self, kind: Kind):
        with self.lock:
            config = approval()
            feed = next((f for f in config.feeds if f.kind == kind), None)
            if feed is None:
                raise SourceError("NO_GRANT")
            reader, fingerprint = self.reader(config, feed)
            if time.monotonic() < self.next_poll.get(kind, 0):
                raise SourceError("POLL_INTERVAL")
            self.next_poll[kind] = time.monotonic() + feed.poll_s
            self.last.pop(kind, None)
            try:
                sample = reader.fetch()
                if self.reader(config, feed)[1] != fingerprint:
                    raise SourceError("GRANT_CHANGED")
                if (sample.kind, sample.source_id, sample.scope) != (
                    kind,
                    feed.source_id,
                    feed.scope,
                ):
                    raise SourceError("SCOPE_MISMATCH")
                if (
                    sample.captured_ms < config.starts_ms
                    or not 0 <= now_ms() - sample.captured_ms < feed.fresh_s * 1000
                ):
                    raise SourceError("INVALID_TIME")
                if self.transport is None and sample.provenance != "LIVE":
                    raise SourceError("FIXTURE_REJECTED")
            except SourceError as exc:
                self.next_poll[kind] = max(self.next_poll[kind], time.monotonic() + exc.retry_after)
                self.last[kind] = (
                    fingerprint,
                    {"status": "FAILED", "reason": exc.reason, "checked_ms": now_ms()},
                )
                raise
            state = "CONNECTED" if self.transport is None else "MOCK"
            self.last[kind] = (
                fingerprint,
                {"status": state, "checked_ms": now_ms(), "captured_ms": sample.captured_ms},
            )
            return {"status": state, "sample": sample}
