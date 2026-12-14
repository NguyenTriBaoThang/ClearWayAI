"""Read-only camera catalog. Only deployment configuration can introduce a remote source."""

from __future__ import annotations

import base64
import subprocess
import threading
from dataclasses import asdict
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import TypeAdapter, ValidationError

from ai.calibration.camera_roi import Geometry, ROIProfile, coverage, load_profile
from apps.api.src.camera_ingestion import CameraStream, SourceInfo
from apps.api.src.camera_providers import (
    AuthorizedSnapshotProvider,
    AuthorizedVideoProvider,
    CameraPolicy,
    Grant,
    LocalReplayProvider,
    SourceError,
)
from apps.api.src.config import settings
from apps.api.src.dispatch_access import require_simulation
from apps.api.src.shadow_observation import observed_input
from data.scripts.audit_camera_sources import REGISTRY, LocalReplay, load_sources
from simulation.experiments.shadow_corridor import run_pair

router = APIRouter(prefix="/api/v2/cameras", tags=["Camera ingestion"])


class Catalog:
    def __init__(self, policy: CameraPolicy, grants: list[Grant], registry: Path = REGISTRY):
        self.sources: dict[str, SourceInfo] = {}
        self.public: dict[str, dict] = {}
        self.clip_digests: dict[str, str] = {}
        self.streams: dict[str, CameraStream] = {}
        self.configuration_error: str | None = None
        slots = threading.BoundedSemaphore(policy.concurrency)
        for source in load_sources(registry).values():
            if isinstance(source, LocalReplay):
                self.clip_digests[source.id] = source.sha256
                info = SourceInfo(
                    source.id, source.name, "REPLAY", source.rights_status, source.attribution, True
                )
                replay = LocalReplayProvider(source, registry.parent, policy)
                self.streams[source.id] = CameraStream(info, replay, slots, 1 / 6, 1 / 6, 10)
            else:
                self.public[source.id] = {
                    "lat": source.lat,
                    "lon": source.lon,
                    "page": source.source_url,
                }
                info = SourceInfo(
                    source.id,
                    source.name,
                    "PORTAL_REFERENCE",
                    source.rights_status,
                    source.attribution,
                    False,
                    source.fallback_id,
                )
            self.sources[source.id] = info
        for grant in grants:
            if grant.id in self.sources:
                raise ValueError("Camera source IDs must be unique")
            info = SourceInfo(
                grant.id,
                grant.name,
                grant.source_type,
                grant.rights_status,
                grant.attribution,
                grant.allow_preview,
            )
            self.sources[info.id] = info
            self.public[info.id] = {
                "lat": grant.public_lat,
                "lon": grant.public_lon,
                "page": str(grant.public_page) if grant.public_page else None,
            }
            provider = (
                AuthorizedSnapshotProvider
                if grant.source_type == "SNAPSHOT"
                else AuthorizedVideoProvider
            )
            self.streams[info.id] = CameraStream(
                info,
                provider(grant, policy),
                slots,
                grant.allowed_poll_interval,
                grant.cache_ttl_s,
                grant.stale_after_s,
            )


@lru_cache(maxsize=1)
def _load_catalog() -> Catalog:
    try:
        grants: list[Grant] = []
        if settings.V2_CAMERA_INGESTION_ENABLED:
            if not settings.CAMERA_GRANTS_FILE:
                raise ValueError("Missing camera grants")
            grants = TypeAdapter(list[Grant]).validate_json(
                Path(settings.CAMERA_GRANTS_FILE).read_bytes()
            )
        return Catalog(CameraPolicy.model_validate_json(settings.CAMERA_POLICY_JSON), grants)
    except (OSError, ValueError):
        # Reject the complete remote configuration without logging private grant data.
        offline = Catalog(CameraPolicy(), [])
        offline.configuration_error = "REMOTE_CONFIG_INVALID"
        return offline


_catalog_lock = threading.Lock()


def camera_catalog() -> Catalog:
    with _catalog_lock:
        return _load_catalog()


def source_health(info: SourceInfo, catalog: Catalog) -> dict:
    stream = catalog.streams.get(info.id)
    if stream is not None:
        return stream.health()
    return {
        **asdict(info),
        "source_id": info.id,
        "mode": "PORTAL_REFERENCE",
        "source_mode": "PORTAL_REFERENCE",
        "status": "BLOCKED_EXTERNAL",
        "coverage": coverage(None, False, "BLOCKED_EXTERNAL"),
        "reported_at": datetime.now(timezone.utc),
        "captured_at": None,
        "ingested_at": None,
        "checked_at": None,
        "freshness": "UNKNOWN",
        "error": "BLOCKED_EXTERNAL",
        "http_status": None,
        "retry_after_s": None,
        "last_successful_frame": None,
        "preview_available": False,
    }


@router.get("")
def list_cameras(response: Response, catalog: Catalog = Depends(camera_catalog)):
    response.headers["Cache-Control"] = "no-store"
    rows = []
    for source in catalog.sources.values():
        health = source_health(source, catalog)
        review = health["coverage"]
        profile = load_profile(source.id)
        if profile and profile.mode != health["mode"]:
            profile = None
        rows.append(
            {
                **asdict(source),
                "configuration_error": catalog.configuration_error,
                "health": {
                    key: health[key]
                    for key in (
                        "source_id",
                        "source_mode",
                        "reported_at",
                        "status",
                        "freshness",
                        "checked_at",
                        "captured_at",
                        "ingested_at",
                        "last_successful_frame",
                        "error",
                        "http_status",
                        "retry_after_s",
                    )
                },
                "roi_version": review["roi_version"],
                "coverage_status": review["status"],
                "public": catalog.public.get(source.id),
                "clip_sha256": catalog.clip_digests.get(source.id),
                "registered_edge": profile.edge_id if profile else None,
                "registered_direction": profile.direction if profile else None,
            }
        )
    return rows


def _source(source_id: str, catalog: Catalog) -> SourceInfo:
    if source_id not in catalog.sources:
        raise HTTPException(404, "Unknown camera source")
    return catalog.sources[source_id]


@router.get("/{source_id}/health")
def camera_health(source_id: str, response: Response, catalog: Catalog = Depends(camera_catalog)):
    info = _source(source_id, catalog)
    response.headers["Cache-Control"] = "no-store"
    return source_health(info, catalog)


@router.get("/{source_id}/observation")
def camera_observation(
    source_id: str,
    response: Response,
    include_preview: bool = False,
    catalog: Catalog = Depends(camera_catalog),
):
    info = _source(source_id, catalog)
    if source_id not in catalog.streams or (include_preview and not info.allow_preview):
        raise HTTPException(403, "Source rights do not permit this request")
    try:
        metadata, preview = catalog.streams[source_id].observe(include_preview)
    except SourceError as exc:
        raise HTTPException(503, exc.reason) from exc
    response.headers["Cache-Control"] = "no-store"
    if include_preview:
        metadata["preview_png"] = base64.b64encode(preview).decode("ascii") if preview else None
    return metadata


@router.post("/{source_id}/roi-preview")
def validate_roi_preview(
    source_id: str,
    version: int,
    geometry: Geometry,
    response: Response,
    catalog: Catalog = Depends(camera_catalog),
):
    """Validate a wall overlay and export T67 annotations without changing active calibration."""
    response.headers["Cache-Control"] = "no-store"
    info = _source(source_id, catalog)
    if not info.allow_preview or source_id not in catalog.streams:
        raise HTTPException(403, "Display permission required")
    review = source_health(info, catalog)["coverage"]
    profile = load_profile(source_id)
    if (
        not profile
        or profile.roi_version != version
        or review["roi_version"] != version
        or review["status"] == "UNKNOWN"
    ):
        raise HTTPException(409, "Refresh the reviewed frame first")
    try:
        ROIProfile.model_validate({**profile.model_dump(), "geometry": geometry.model_dump()})
    except ValidationError as exc:
        raise HTTPException(422, "Invalid ROI for this image") from exc
    return {
        "camera_id": source_id,
        "base_version": version,
        "status": "DRAFT",
        "annotations": {**geometry.model_dump(), "pose_boxes": [a.box for a in profile.anchors]},
    }


_shadow_slot = threading.Lock()


@router.post("/{source_id}/shadow", dependencies=[Depends(require_simulation)])
def shadow_comparison(
    source_id: str, response: Response, catalog: Catalog = Depends(camera_catalog)
):
    """Run a fixed local experiment. No client-supplied plans, URLs or actuator targets."""
    info = _source(source_id, catalog)
    if not _shadow_slot.acquire(blocking=False):
        raise HTTPException(429, "A shadow comparison is in progress")
    try:
        observed = observed_input(info, catalog.streams.get(source_id))
        simulated = run_pair(observed["state"])
    except FileNotFoundError as exc:
        raise HTTPException(
            503, "Check the local replay, SUMO and netconvert installation"
        ) from exc
    except (OSError, SourceError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, "Shadow input or SUMO replay failed verification") from exc
    finally:
        _shadow_slot.release()
    response.headers["Cache-Control"] = "no-store"
    return {"requested_source_id": source_id, "observed": observed, "simulated": simulated}
