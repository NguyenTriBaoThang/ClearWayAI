"""Read one bounded frame from a reviewed source. Providers never persist media."""

from __future__ import annotations

import hashlib
import io
import ipaddress
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import Message
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Generic, Literal, Protocol, TypeVar

import httpx
from PIL import Image
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, model_validator

from data.scripts.audit_camera_sources import LocalReplay, replay_path


class CameraPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    hosts: dict[str, str] = Field(default_factory=dict)  # reviewed hostname -> public IP
    timeout_s: float = Field(default=4, gt=0, le=15)
    max_bytes: int = Field(default=2_000_000, ge=1024, le=8_000_000)
    concurrency: int = Field(default=2, ge=1, le=4)


class Grant(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_min_length=1, allow_inf_nan=False, hide_input_in_errors=True
    )
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    name: str
    source_type: Literal["SNAPSHOT", "VIDEO"]
    url: str = Field(repr=False)
    bearer_token_env: str | None = Field(
        default=None, pattern=r"^CLEARWAY_CAMERA_TOKEN_[A-Z0-9_]+$", repr=False
    )
    expires_at: AwareDatetime | None = None
    rights_status: Literal["AUTHORIZED"]
    authorization_ref: str
    attribution: str
    allow_preview: bool = False
    allowed_poll_interval: float = Field(gt=0)
    cache_ttl_s: float = Field(gt=0, le=60)
    stale_after_s: float = Field(gt=0)
    public_lat: float | None = Field(default=None, ge=-90, le=90)
    public_lon: float | None = Field(default=None, ge=-180, le=180)
    public_page: HttpUrl | None = None

    @model_validator(mode="after")
    def public_metadata(self):
        if (self.public_lat is None) != (self.public_lon is None):
            raise ValueError("Publish both map coordinates or neither")
        page = self.public_page
        if page and (
            page.scheme != "https"
            or page.username
            or page.password
            or page.query
            or page.fragment
            or str(page).rstrip("/") == self.url.split("?")[0].rstrip("/")
        ):
            raise ValueError("Provide a separate public HTTPS information page")
        return self


class SourceError(Exception):
    def __init__(self, reason: str, status: int | None = None, retry_after: float = 0):
        super().__init__(reason)
        self.reason = reason
        self.status = status
        self.retry_after = retry_after


@dataclass
class Frame:
    image: Image.Image
    captured_at: datetime | None = None
    etag: str | None = None
    replay_frame: int | None = None
    conditions: tuple[str, ...] = ()
    media_time_s: float | None = None


def scene_conditions(header: str) -> tuple[str, ...]:
    return tuple(
        sorted({s.strip().upper() for s in header.split(",")} & {"RAIN", "DARK", "OCCLUDED"})
    )


class Provider(Protocol):
    def read(self, etag: str | None) -> Frame: ...


def capture_time(value: str | None) -> datetime | None:
    if value:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if dt.tzinfo and dt <= datetime.now(timezone.utc):
                return dt.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            pass
    return None


def retry_delay(value: str | None) -> float:
    if not value:
        return 0
    if value.isascii() and value.isdigit() and len(value) <= 12:
        return float(value)
    try:
        return max(0.0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return 0


def decode_image(data: bytes, fmt: str) -> Image.Image:
    # Reject unrelated formats before third-party Pillow hooks try optional codecs.
    signatures = {"JPEG": b"\xff\xd8\xff", "PNG": b"\x89PNG\r\n\x1a\n"}
    if fmt not in signatures or not data.startswith(signatures[fmt]):
        raise SourceError("INVALID_IMAGE")
    try:
        with Image.open(io.BytesIO(data), formats=[fmt]) as image:
            if image.width * image.height > 4_194_304:
                raise SourceError("IMAGE_TOO_LARGE")
            image.verify()
        with Image.open(io.BytesIO(data), formats=[fmt]) as image:
            return image.convert("RGB")
    except (OSError, SyntaxError, ValueError, ImportError, Image.DecompressionBombError) as exc:
        raise SourceError("INVALID_IMAGE") from exc


class ReadGrant(Protocol):
    @property
    def url(self) -> str: ...

    @property
    def expires_at(self) -> datetime | None: ...

    @property
    def bearer_token_env(self) -> str | None: ...


Payload = TypeVar("Payload")


class PinnedReader(Generic[Payload]):
    """Bounded HTTPS GET shared by camera frames and shadow telemetry."""

    def __init__(
        self, grant: ReadGrant, policy: CameraPolicy, transport: httpx.BaseTransport | None = None
    ):
        self.grant = grant
        self.policy = policy
        self.transport = transport
        try:
            url = httpx.URL(grant.url)
        except httpx.InvalidURL:
            raise ValueError("Invalid camera origin") from None
        self.host = url.host
        if (
            url.scheme != "https"
            or url.port not in (None, 443)
            or url.userinfo
            or url.fragment
            or self.host not in policy.hosts
        ):
            raise ValueError("Camera requires an approved HTTPS origin")
        address = ipaddress.ip_address(policy.hosts[self.host])
        if not address.is_global or address.is_multicast or getattr(address, "ipv4_mapped", None):
            raise ValueError("Camera origin requires a public unicast address")
        self.target = url.copy_with(host=str(address))

    def decode(self, response: httpx.Response, chunks) -> Payload:
        raise NotImplementedError

    def authorization(self) -> dict[str, str]:
        """Resolve a grant's optional bearer token only inside the API process."""
        if (
            self.grant.expires_at is not None
            and datetime.now(timezone.utc) >= self.grant.expires_at
        ):
            raise SourceError("GRANT_EXPIRED")
        name = self.grant.bearer_token_env
        if name is None:
            return {}
        token = os.environ.get(name, "")
        if not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
            raise SourceError("CREDENTIAL_UNAVAILABLE")
        return {"Authorization": f"Bearer {token}"}

    def fetch(self, etag: str | None = None) -> Payload:
        headers = {"Host": self.host, "Accept-Encoding": "identity", **self.authorization()}
        if etag:
            headers["If-None-Match"] = etag
        deadline = time.monotonic() + self.policy.timeout_s
        try:
            with (
                httpx.Client(
                    transport=self.transport, trust_env=False, timeout=self.policy.timeout_s
                ) as client,
                client.stream(
                    "GET",
                    self.target,
                    headers=headers,
                    extensions={"sni_hostname": self.host},
                    follow_redirects=False,
                ) as res,
            ):
                status = res.status_code
                if status != 200:
                    reason = {
                        304: "NOT_MODIFIED",
                        401: "FORBIDDEN",
                        403: "FORBIDDEN",
                        429: "RATE_LIMITED",
                    }.get(status, "OFFLINE" if status >= 500 else "HTTP_REJECTED")
                    raise SourceError(reason, status, retry_delay(res.headers.get("retry-after")))
                if res.headers.get("content-encoding", "identity").lower() != "identity":
                    raise SourceError("INVALID_ENCODING")
                size = res.headers.get("content-length")
                if size and (
                    not size.isascii()
                    or not size.isdigit()
                    or len(size) > 10
                    or int(size) > self.policy.max_bytes
                ):
                    raise SourceError("TOO_LARGE")

                def chunks():
                    total = 0
                    for chunk in res.iter_raw():
                        total += len(chunk)
                        if total > self.policy.max_bytes:
                            raise SourceError("TOO_LARGE")
                        if time.monotonic() > deadline:
                            raise SourceError("TIMEOUT")
                        yield chunk

                payload = self.decode(res, chunks())
                self.authorization()  # A grant can expire during the read.
                return payload
        except httpx.TimeoutException as exc:
            raise SourceError("TIMEOUT") from exc
        except httpx.RequestError as exc:
            raise SourceError("OFFLINE") from exc


class RemoteProvider(PinnedReader[Frame]):
    def read(self, etag: str | None) -> Frame:
        return self.fetch(etag)

    def decode(self, response, chunks) -> Frame:
        frame = self.decode_frame(response, chunks)
        tag = response.headers.get("etag", "")
        frame.etag = tag if re.fullmatch(r'(?:W/)?"[!-~]{0,200}"', tag) else None
        return frame

    def decode_frame(self, response, chunks) -> Frame:
        raise NotImplementedError


class AuthorizedSnapshotProvider(RemoteProvider):
    def decode_frame(self, response, chunks) -> Frame:
        mime = response.headers.get("content-type", "").partition(";")[0].strip().lower()
        fmt = {"image/png": "PNG", "image/jpeg": "JPEG"}.get(mime)
        if fmt is None:
            raise SourceError("INVALID_MIME")
        return Frame(
            decode_image(b"".join(chunks), fmt),
            capture_time(response.headers.get("x-capture-timestamp")),
            conditions=scene_conditions(response.headers.get("x-scene-conditions", "")),
        )


class AuthorizedVideoProvider(RemoteProvider):
    """Sample the first complete JPEG part of an authorized MJPEG stream, then disconnect."""

    def decode_frame(self, response, chunks) -> Frame:
        content_type = Message()
        content_type["content-type"] = response.headers.get("content-type", "")
        boundary = content_type.get_boundary() or ""
        if content_type.get_content_type() != "multipart/x-mixed-replace" or not re.fullmatch(
            r"[ -~]{1,70}", boundary
        ):
            raise SourceError("INVALID_MIME")
        marker = b"--" + boundary.encode("ascii")
        buffer = bytearray()
        body = 0
        part_length = None
        captured = None
        conditions: tuple[str, ...] = ()
        for chunk in chunks:
            previous = len(buffer)
            buffer.extend(chunk)
            if not body:
                head, sep, _ = buffer.partition(b"\r\n\r\n")
                if len(head) > 4096:
                    raise SourceError("INVALID_VIDEO")
                if not sep:
                    continue
                lines = head.lstrip(b"\r\n").split(b"\r\n")
                if lines[0] != marker or not any(
                    re.fullmatch(rb"content-type:\s*image/jpeg\s*", line.lower())
                    for line in lines[1:]
                ):
                    raise SourceError("INVALID_VIDEO")
                for line in lines[1:]:
                    key, _, value = line.partition(b":")
                    if key.lower() == b"x-capture-timestamp":
                        captured = capture_time(value.strip().decode("ascii", errors="replace"))
                    elif key.lower() == b"x-scene-conditions":
                        conditions = scene_conditions(value.decode("ascii", errors="replace"))
                    elif key.lower() == b"content-length":
                        value = value.strip()
                        if (
                            not value.isdigit()
                            or len(value) > 10
                            or int(value) > self.policy.max_bytes
                        ):
                            raise SourceError("INVALID_VIDEO")
                        part_length = int(value)
                body = len(head) + 4
            if part_length is not None:
                if len(buffer) >= body + part_length:
                    return Frame(
                        decode_image(bytes(buffer[body : body + part_length]), "JPEG"),
                        captured,
                        conditions=conditions,
                    )
                continue
            end = buffer.find(b"\r\n" + marker, max(body, previous - len(marker) - 2))
            if end >= 0:
                return Frame(
                    decode_image(bytes(buffer[body:end]), "JPEG"), captured, conditions=conditions
                )
        raise SourceError("INVALID_VIDEO")


class LocalReplayProvider:
    """Play the digest-pinned T65 Y4M fixture on its own six-FPS timeline."""

    def __init__(self, source: LocalReplay, directory: Path, policy: CameraPolicy):
        self.source, self.directory, self.policy = source, directory, policy
        self.started = time.monotonic()

    def read(self, etag: str | None) -> Frame:
        try:
            with replay_path(self.source, self.directory).open("rb") as file:
                data = file.read(self.policy.max_bytes + 1)
        except (OSError, ValueError) as exc:
            raise SourceError("OFFLINE") from exc
        if (
            len(data) > self.policy.max_bytes
            or hashlib.sha256(data).hexdigest() != self.source.sha256
        ):
            raise SourceError("INVALID_REPLAY")
        return self.decode(data, int((time.monotonic() - self.started) * 6))

    @staticmethod
    def decode(data: bytes, sequence: int) -> Frame:
        """Decode a media-clock sample from the verified six-FPS replay."""
        header, _, frames = data.partition(b"\n")
        stride = 6 + 64 * 32 * 3 // 2
        if (
            header != b"YUV4MPEG2 W64 H32 F6:1 Ip A1:1 C420jpeg"
            or not frames
            or len(frames) % stride
        ):
            raise SourceError("INVALID_REPLAY")
        index = sequence % (len(frames) // stride)
        start = index * stride
        if frames[start : start + 6] != b"FRAME\n":
            raise SourceError("INVALID_REPLAY")
        image = Image.frombytes("L", (64, 32), frames[start + 6 : start + 6 + 64 * 32]).convert(
            "RGB"
        )
        return Frame(image, replay_frame=index, media_time_s=sequence / 6)
