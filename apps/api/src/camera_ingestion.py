"""On-demand camera reads, per-source sampling policy and short-lived safe previews."""

from __future__ import annotations

import hashlib
import io
import math
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from PIL import Image, ImageFilter

from ai.calibration.camera_roi import ROIProfile, coverage, load_profile
from ai.detection.camera_perception import CameraPerception, TrafficObservation, visibility_flags
from ai.localization.observation_layer import ground_layer
from ai.state.camera_congestion import CameraCongestion
from apps.api.src.camera_providers import Frame, Provider, RemoteProvider, SourceError


@dataclass(frozen=True)
class SourceInfo:
    id: str
    name: str
    source_type: str
    rights_status: str
    attribution: str
    allow_preview: bool
    fallback_id: str | None = None


def safe_preview(frame: Frame, replay: bool) -> bytes:
    image = frame.image
    if not replay:
        # Field imagery has no verified face/plate detector. Blur the entire
        # frame at very low spatial resolution before encoding anything for display.
        image = image.resize((8, 6), Image.Resampling.BOX).filter(ImageFilter.GaussianBlur(2))
        image = image.resize((160, 120), Image.Resampling.BILINEAR)
    image.info.clear()
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


class CameraStream:
    def __init__(
        self,
        info: SourceInfo,
        provider: Provider,
        slots: threading.BoundedSemaphore,
        interval: float,
        ttl: float,
        stale_after: float,
    ):
        self.info, self.provider, self.slots = info, provider, slots
        self.interval, self.ttl, self.stale_after = interval, ttl, stale_after
        self.lock = threading.RLock()
        self.next_read = 0.0
        self.etag: str | None = None
        self.digest: bytes | None = None
        self.changed_at = 0.0
        self.checked: datetime | None = None
        self.ingested: datetime | None = None
        self.capture: datetime | None = None
        self.index: int | None = None
        self.last_success: dict | None = None
        self.http_status: int | None = None
        self.state = "UNOBSERVED"
        self.preview: bytes | None = None
        self.expiry = 0.0
        self.timer: threading.Timer | None = None
        self.frame_profile: ROIProfile | None = None
        self.invalidated_version = 0
        self.perception = CameraPerception()
        self.congestion = CameraCongestion()
        self.traffic: TrafficObservation | None = None

    def _observation(self, meta: dict) -> TrafficObservation:
        return TrafficObservation(
            source_id=self.info.id,
            source_type=self.info.source_type,
            mode=meta["mode"],
            captured_at=self.capture,
            ingested_at=self.ingested,
            roi_version=meta["coverage"]["roi_version"],
            edge_id=meta["coverage"]["edge_id"],
            calibration_version=meta["coverage"]["calibration_version"],
        )

    def _coverage(self, status: str) -> dict:
        profile = load_profile(self.info.id)
        if profile is None:
            return coverage(None, False, "PROFILE_UNAVAILABLE")
        if profile.roi_version <= self.invalidated_version:
            return coverage(profile, False, "POSE_CHANGED")
        if status not in {"OK", "DUPLICATE"}:
            return coverage(profile, False, status)
        if profile != self.frame_profile:
            return coverage(profile, False, "AWAITING_REVIEWED_FRAME")
        return coverage(profile, True, "STATIC_ANCHORS_MATCH")

    def _expire(self, expiry: float) -> None:
        with self.lock:
            if self.expiry == expiry:
                self.preview = None

    def _metadata(self) -> dict:
        stale = (
            self.capture is not None
            and (datetime.now(timezone.utc) - self.capture).total_seconds() >= self.stale_after
        )
        stuck = self.state == "DUPLICATE" and time.monotonic() - self.changed_at >= self.stale_after
        status = "STALE" if (stale or stuck) and self.state in {"OK", "DUPLICATE"} else self.state
        mode = "DEMO_FIXTURE" if self.info.source_type == "REPLAY" else "AUTHORIZED_READ_ONLY"
        error = None if status in {"OK", "DUPLICATE", "UNOBSERVED"} else status
        return {
            "source_id": self.info.id,
            "source_type": self.info.source_type,
            "mode": mode,
            "source_mode": mode,
            "reported_at": datetime.now(timezone.utc),
            "last_successful_frame": self.last_success,
            "error": error,
            "http_status": self.http_status,
            "retry_after_s": math.ceil(max(0, self.next_read - time.monotonic()))
            if math.isfinite(self.next_read)
            else None,
            "status": status,
            "coverage": self._coverage(status),
            "duplicate": self.state == "DUPLICATE",
            "captured_at": self.capture,
            "ingested_at": self.ingested,
            "checked_at": self.checked,
            "freshness": "STALE"
            if stale or stuck
            else "UNKNOWN"
            if self.capture is None or error
            else "FRESH",
            "replay_frame": self.index,
            "preview_available": not error
            and self.preview is not None
            and time.monotonic() < self.expiry,
        }

    def _check_access(self) -> None:
        # A cached preview must not outlive permission, even inside the polling interval.
        if isinstance(self.provider, RemoteProvider):
            try:
                self.provider.authorization()
            except SourceError as exc:
                self.state = exc.reason
                self.preview = self.etag = self.traffic = None
                self.http_status = None
                self.perception.reset()
                self.congestion.reset()

    def health(self) -> dict:
        with self.lock:
            self._check_access()
            return self._metadata()

    def observe(self, include_preview: bool = False) -> tuple[dict, bytes | None]:
        with self.lock:
            self._check_access()
            now = time.monotonic()
            fresh_preview = None
            if now >= self.next_read:
                if not self.slots.acquire(blocking=False):
                    raise SourceError("BUSY")
                try:
                    fresh_preview = self._refresh(include_preview)
                finally:
                    self.slots.release()
            meta = self._metadata()
            traffic = self.traffic
            if traffic is None or meta["coverage"]["status"] == "UNKNOWN":
                gated = self._observation(meta)
                reason = (
                    meta["status"]
                    if meta["status"] not in {"OK", "DUPLICATE"}
                    else meta["coverage"]["reason"]
                )
                gated.quality_flags = sorted({reason, *(traffic.quality_flags if traffic else [])})
                traffic = gated
                self.perception.reset()
            estimate = self.congestion.estimate(traffic, self.frame_profile, meta["freshness"])
            if meta["freshness"] == "FRESH" and self.capture:
                age = (datetime.now(timezone.utc) - self.capture).total_seconds()
                if meta["duplicate"]:
                    age = max(age, time.monotonic() - self.changed_at)
                meta["fresh_for_s"] = max(0, self.stale_after - age)
            meta["congestion"] = asdict(estimate)
            # Preserve subsecond sampling permissions for video. The public
            # retry_after_s is rounded up and would break continuous tracks.
            if meta["status"] in {"OK", "DUPLICATE"}:
                meta["sample_after_ms"] = math.ceil(
                    1000 * max(0, self.next_read - time.monotonic())
                )
            meta["ground_layer"] = ground_layer(
                traffic,
                self.frame_profile,
                self.perception.session_id,
                allow_tracks=self.info.allow_preview,
                stale=meta["freshness"] == "STALE",
            )
            meta["traffic_observation"] = traffic.model_dump()
            for metric in ("flow_vph", "speed_kmh", "queue_length_m"):
                value = getattr(estimate, metric)
                meta["traffic_observation"][metric] = value
                meta["traffic_observation"]["metric_availability"][metric] = value is not None
            if not include_preview or not self.info.allow_preview:
                meta["traffic_observation"]["boxes"] = None
            if not self.info.allow_preview:
                meta["traffic_observation"]["trajectories"] = None
                meta["traffic_observation"]["metric_availability"]["trajectories"] = False
            if fresh_preview is not None:
                meta["preview_available"] = True
                return meta, fresh_preview
            return meta, self.preview if meta["preview_available"] else None

    def _refresh(self, include_preview: bool) -> bytes | None:
        for attempt in range(2):
            try:
                valid_preview = self.preview is not None and time.monotonic() < self.expiry
                validator = self.etag
                if include_preview and not valid_preview:
                    validator = None
                frame = self.provider.read(validator)
            except SourceError as exc:
                self.checked = datetime.now(timezone.utc)
                self.http_status = exc.status
                delay = max(self.interval, exc.retry_after, min(2**attempt, 4))
                self.next_read = time.monotonic() + delay
                if exc.reason == "NOT_MODIFIED" and validator and self.digest is not None:
                    self.state = "DUPLICATE"
                    self.next_read = time.monotonic() + max(self.interval, self.ttl)
                    return None
                if attempt == 0 and exc.reason in {"TIMEOUT", "OFFLINE"} and delay <= 1:
                    time.sleep(delay)
                    continue
                self.state = exc.reason if exc.reason != "NOT_MODIFIED" else "INVALID_RESPONSE"
                self.traffic = None
                self.perception.reset()
                self.preview = self.etag = None
                if self.state == "FORBIDDEN":
                    self.next_read = float("inf")
                return None
            self.checked = self.ingested = datetime.now(timezone.utc)
            self.http_status = 200 if isinstance(self.provider, RemoteProvider) else None
            self.next_read = time.monotonic() + max(self.interval, self.ttl)
            digest = hashlib.sha256(frame.image.tobytes() + str(frame.image.size).encode()).digest()
            self.state = "DUPLICATE" if self.digest == digest else "OK"
            if self.state == "OK":
                self.changed_at = time.monotonic()
            self.digest, self.capture, self.etag = digest, frame.captured_at, frame.etag
            if (
                frame.replay_frame is not None
                and self.index is not None
                and frame.replay_frame <= self.index
            ):
                self.perception.reset()
                self.congestion.reset()
            self.index = frame.replay_frame
            profile = load_profile(self.info.id)
            mode = "DEMO_FIXTURE" if self.info.source_type == "REPLAY" else "AUTHORIZED_READ_ONLY"
            self.frame_profile = None
            if profile and profile.mode == mode:
                if profile.pose_matches(frame.image):
                    self.frame_profile = profile
                else:
                    self.invalidated_version = max(self.invalidated_version, profile.roi_version)
            meta = self._metadata()
            sample = self._observation(meta)
            sample.media_time_s = frame.media_time_s
            if profile and meta["coverage"]["status"] != "UNKNOWN":
                self.traffic = self.perception.process(
                    sample, frame.image, profile, frame.conditions
                )
            else:
                self.perception.reset()
                sample.quality_flags = visibility_flags(frame.image, frame.conditions)
                self.traffic = sample
            if meta["status"] == "OK":
                self.last_success = {
                    "captured_at": self.capture,
                    "ingested_at": self.ingested,
                    "replay_frame": self.index,
                    "media_time_s": frame.media_time_s,
                }
            if meta["status"] == "STALE":
                self.preview = self.etag = None
                return None
            if self.info.allow_preview:
                self.preview = safe_preview(frame, self.info.source_type == "REPLAY")
                if self.timer:
                    self.timer.cancel()
                self.expiry = time.monotonic() + self.ttl
                self.timer = threading.Timer(self.ttl, self._expire, (self.expiry,))
                self.timer.daemon = True
                self.timer.start()
                return self.preview
            return None
        return None
