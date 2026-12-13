"""Reduce read-only camera metadata to a single, explicitly sourced load band."""

import base64
import hashlib
import json
from datetime import datetime, timezone

from ai.calibration.camera_roi import load_profile
from apps.api.src.camera_ingestion import safe_preview
from apps.api.src.camera_providers import LocalReplayProvider, SourceError
from data.scripts.audit_camera_sources import REGISTRY, LocalReplay, load_sources, replay_path
from simulation.experiments.shadow_corridor import BANDS

REPLAY_ID = "clearway-road-replay"


def reviewed_replay() -> dict:
    """Use a reviewed label on the exact pinned frame, independent of detector availability."""
    source = load_sources()[REPLAY_ID]
    if not isinstance(source, LocalReplay):
        raise ValueError("Missing local replay")
    data = replay_path(source, REGISTRY.parent).read_bytes()
    labels = json.loads((REGISTRY.parent / "congestion_holdout.json").read_bytes())
    roi = load_profile(source.id)
    sample = labels["samples"][0]
    frame = LocalReplayProvider.decode(data, sample["frame"])
    if (
        not roi
        or labels["source_id"] != source.id
        or not hashlib.sha256(data).hexdigest() == labels["clip_sha256"] == source.sha256
        or labels["mode"] != roi.mode
        or roi.mode != "DEMO_FIXTURE"
        or labels["roi_version"] != roi.roi_version
        or not roi.pose_matches(frame.image)
        or frame.replay_frame != sample["frame"]
        or sample["state"] not in BANDS
    ):
        raise ValueError("Unverified replay annotation")
    return {
        "source_id": source.id,
        "source_type": "REPLAY",
        "mode": roi.mode,
        "attribution": source.attribution,
        "method": "MANUAL_REVIEW",
        "clip_sha256": source.sha256,
        "review_date": labels["review_date"],
        "captured_at": None,
        "ingested_at": datetime.now(timezone.utc).isoformat(),
        "media_time_s": frame.media_time_s,
        "replay_frame": frame.replay_frame,
        "roi_version": roi.roi_version,
        "edge_id": roi.edge_id,
        "direction": roi.direction,
        "state": sample["state"],
        "count": sample["count"],
        "confidence": None,
        "occupancy": None,
        "flow_vph": None,
        "preview_png": base64.b64encode(safe_preview(frame, True)).decode("ascii"),
    }


def observed_input(info, stream) -> dict:
    reason = None
    if info.rights_status == "AUTHORIZED" and info.source_type in {"SNAPSHOT", "VIDEO"} and stream:
        try:
            meta, _ = stream.observe(False)
        except SourceError as exc:
            reason = exc.reason
        else:
            band, coverage = meta["congestion"], meta["coverage"]
            if meta["status"] not in {"OK", "DUPLICATE"}:
                reason = meta["status"]
            elif meta["freshness"] != "FRESH" or not meta["captured_at"]:
                reason = "FRESHNESS_UNKNOWN"
            elif (
                meta["source_id"] != info.id
                or meta["source_type"] != info.source_type
                or meta["mode"] != "AUTHORIZED_READ_ONLY"
                or coverage["status"] not in {"PROXY_ONLY", "METRIC"}
                or band["state"] not in BANDS
                or band["confidence"] is None
                or band["reason"] != "REVIEWED_OCCUPANCY_BANDS"
            ):
                reason = "NO_REVIEWED_BAND"
            else:
                return {
                    "source_id": info.id,
                    "source_type": info.source_type,
                    "mode": meta["mode"],
                    "attribution": info.attribution,
                    "method": band["reason"],
                    "model_id": meta["traffic_observation"]["model_id"],
                    "captured_at": meta["captured_at"],
                    "ingested_at": meta["ingested_at"],
                    "media_time_s": None,
                    "roi_version": coverage["roi_version"],
                    "edge_id": coverage["edge_id"],
                    "direction": coverage["direction"],
                    "state": band["state"],
                    "count": band["count"],
                    "confidence": band["confidence"],
                    "occupancy": band["smoothed_occupancy"],
                    "flow_vph": band["flow_vph"]
                    if info.source_type == "VIDEO" and coverage["status"] == "METRIC"
                    else None,
                    "fallback_reason": None,
                }
    elif info.id != REPLAY_ID:
        reason = info.rights_status if info.rights_status == "BLOCKED_EXTERNAL" else "OFFLINE"
    return {**reviewed_replay(), "fallback_reason": reason}
