"""Read-only camera catalog. Only deployment configuration can introduce a remote source."""

from __future__ import annotations

import base64
import subprocess
import threading
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import TypeAdapter

from ai.calibration.camera_roi import coverage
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
        self.streams: dict[str, CameraStream] = {}
        slots = threading.BoundedSemaphore(policy.concurrency)
        for source in load_sources(registry).values():
            if isinstance(source, LocalReplay):
                info = SourceInfo(
                    source.id, source.name, "REPLAY", source.rights_status, source.attribution, True
                )
                replay = LocalReplayProvider(source, registry.parent, policy)
                self.streams[source.id] = CameraStream(info, replay, slots, 1 / 6, 1 / 6, 10)
            else:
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
    grants: list[Grant] = []
    if settings.V2_CAMERA_INGESTION_ENABLED and settings.CAMERA_GRANTS_FILE:
        grants = TypeAdapter(list[Grant]).validate_json(
            Path(settings.CAMERA_GRANTS_FILE).read_bytes()
        )
    return Catalog(CameraPolicy.model_validate_json(settings.CAMERA_POLICY_JSON), grants)


_catalog_lock = threading.Lock()


def camera_catalog() -> Catalog:
    with _catalog_lock:
        return _load_catalog()


@router.get("")
def list_cameras(catalog: Catalog = Depends(camera_catalog)):
    rows = []
    for source in catalog.sources.values():
        stream = catalog.streams.get(source.id)
        review = (
            stream.health()["coverage"] if stream else coverage(None, False, "BLOCKED_EXTERNAL")
        )
        rows.append(
            {
                **asdict(source),
                "roi_version": review["roi_version"],
                "coverage_status": review["status"],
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
    if source_id not in catalog.streams:
        return {
            **asdict(info),
            "status": "BLOCKED_EXTERNAL",
            "coverage": coverage(None, False, "BLOCKED_EXTERNAL"),
            "captured_at": None,
            "ingested_at": None,
        }
    return catalog.streams[source_id].health()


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
