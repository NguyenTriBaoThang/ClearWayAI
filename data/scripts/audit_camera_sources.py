"""Validate the T65 registry offline. Optionally check the two public document headers."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

REGISTRY = Path(__file__).resolve().parents[1] / "cameras/registry.json"
PORTAL = "https://giaothong.hochiminhcity.gov.vn/"
DOCUMENTS = (PORTAL + "TermOfUse/", PORTAL + "Userguide/")


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", str_min_length=1)
    id: str
    name: str
    attribution: str
    license_notes: str
    provenance: str
    allowed_poll_interval: None
    observed_at: None
    coverage_direction: str | None


class PortalCandidate(Source):
    source_type: Literal["PORTAL_REFERENCE"]
    source_url: Literal["https://giaothong.hochiminhcity.gov.vn/"]
    rights_status: Literal["BLOCKED_EXTERNAL"]
    health: Literal["UNKNOWN"]
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    fallback_id: str


class LocalReplay(Source):
    source_type: Literal["LOCAL_VIDEO"]
    rights_status: Literal["PROJECT_FIXTURE"]
    health: Literal["AVAILABLE_OFFLINE"]
    lat: None
    lon: None
    source_url: str = Field(pattern=r"^[A-Za-z0-9_-]+\.y4m$")
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


def load_sources(path: Path = REGISTRY) -> dict[str, PortalCandidate | LocalReplay]:
    entries = TypeAdapter(list[PortalCandidate | LocalReplay]).validate_python(
        json.loads(path.read_text(encoding="utf-8"))["sources"]
    )
    by_id = {s.id: s for s in entries}
    if not entries or len(entries) != len(by_id):
        raise ValueError("Registry must have sources with unique IDs")
    return by_id


def replay_path(replay: LocalReplay, directory: Path) -> Path:
    clip = (directory / replay.source_url).resolve()
    if not clip.is_relative_to(directory.resolve()) or not clip.is_file():
        raise ValueError(f"Missing or non-local replay for {replay.id}")
    return clip


def audit_registry(path: Path = REGISTRY) -> list[dict]:
    by_id = load_sources(path)
    results = []
    for source in by_id.values():
        replay = by_id.get(source.fallback_id) if isinstance(source, PortalCandidate) else source
        if not isinstance(replay, LocalReplay):
            raise ValueError(f"Missing authorized local fallback for {source.id}")
        clip = replay_path(replay, path.parent)
        if hashlib.sha256(clip.read_bytes()).hexdigest() != replay.sha256:
            raise ValueError(f"Replay digest mismatch for {source.id}")
        results.append(
            {
                "source_id": source.id,
                "rights_status": source.rights_status,
                "selected_source_id": replay.id,
                "mode": "DEMO_FIXTURE",
                "media_request_sent": False,
                "http_status": None,
                "content_type": None,
                "observed_at": None,
                "freshness_seconds": None,
                "reason": "WRITTEN_PERMISSION_REQUIRED"
                if isinstance(source, PortalCandidate)
                else "LOCAL_DIGEST_VERIFIED",
            }
        )
    return results


def check_documents(client: httpx.Client) -> list[dict]:
    """One HEAD per public document. Keep only an allowlisted MIME type and error category."""
    results = []
    for url in DOCUMENTS:
        status = mime = error = None
        try:
            response = client.head(url, follow_redirects=False, timeout=5)
            status = response.status_code
            media_type = response.headers.get("content-type", "").partition(";")[0].strip().lower()
            mime = (
                media_type
                if media_type in {"text/html", "text/plain", "application/xhtml+xml"}
                else None
            )
            if not response.is_success:
                error = "HTTP_ERROR"
        except httpx.RequestError as exc:
            error = type(exc).__name__
        results.append(
            {
                "source_url": url,
                "method": "HEAD",
                "mode": "DOCUMENT_REVIEW",
                "checked_at": datetime.now(timezone.utc).isoformat(),
                "http_status": status,
                "content_type": mime,
                "error": error,
                "freshness_seconds": None,
            }
        )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-documents", action="store_true")
    args = parser.parse_args()
    report = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "sources": audit_registry(),
        "documents": [],
    }
    if args.check_documents:
        with httpx.Client() as client:
            report["documents"] = check_documents(client)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
