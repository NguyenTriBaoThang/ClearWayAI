"""Verify the frozen T70 release offline and optionally score its test sessions."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import date, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
from PIL import Image
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from ai.calibration.camera_roi import DIRECTORY, ROIProfile, load_profile
from ai.detection.camera_perception import (
    MODEL,
    MODEL_DIR,
    CameraPerception,
    TrafficObservation,
    road_mask,
)
from ai.state.camera_congestion import CameraCongestion
from ai.state.evaluate_camera_congestion import score
from apps.api.src.camera_providers import LocalReplayProvider
from data.scripts.audit_camera_sources import REGISTRY, LocalReplay, load_sources, replay_path
from data.scripts.check_dataset_leakage import check_disjoint_cameras, compute_file_sha256

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "data/pilots/hcmc_v2/manifest.json"
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]+$")]
NonNegative = Annotated[float, Field(ge=0)]
Count = Annotated[int, Field(strict=True, ge=0)]
SPLITS = ("train", "val", "test")


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_min_length=1)


class Clearance(Record):
    green_s: NonNegative
    cleared_s: NonNegative


class Sample(Record):
    frame: Count
    time_s: NonNegative
    rgb_sha256: Digest
    image_file: str | None = None
    count: Count | None
    occupied_px: Count | None
    road_px: Annotated[int, Field(strict=True, gt=0)]
    congestion: Literal["FREE", "MODERATE", "HEAVY", "CRITICAL", "UNKNOWN"]
    queue_m: NonNegative | None
    clearance: Clearance | None


class Session(Record):
    session_id: Id
    camera_id: Id
    mode: Literal["DEMO_FIXTURE", "HCMC_FIELD"]
    kind: Literal["SNAPSHOT", "VIDEO"]
    split: Literal["train", "val", "test"]
    captured_start: AwareDatetime | None
    local_day: date | None
    duration_s: NonNegative
    roi_version: Annotated[int, Field(gt=0)]
    roi_sha256: Digest
    parent_sha256: Digest | None
    parent_file: str | None = None
    license: str
    privacy: Literal["SYNTHETIC_NO_PERSONAL_DATA", "REDACTION_REVIEWED"]
    samples: list[Sample] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_session(self):
        local = timezone(timedelta(hours=7))
        if self.mode == "HCMC_FIELD":
            if (
                self.captured_start is None
                or self.captured_start.astimezone(local).date() != self.local_day
            ):
                raise ValueError("Field session requires capture time and matching HCMC day")
            if self.privacy != "REDACTION_REVIEWED":
                raise ValueError("Field media require reviewed redaction")
            end = self.captured_start + timedelta(seconds=self.duration_s)
            if end.astimezone(local).date() != self.local_day:
                raise ValueError("Split sessions at the HCMC day boundary")
        elif self.captured_start or self.local_day or self.privacy != "SYNTHETIC_NO_PERSONAL_DATA":
            raise ValueError("Fixture uses its media clock and synthetic privacy status")
        if self.kind == "VIDEO" and not self.parent_sha256:
            raise ValueError("Video requires a parent clip digest")
        if self.kind == "SNAPSHOT" and (self.parent_file or self.parent_sha256):
            raise ValueError("Independent snapshots use individual image digests")
        prev_frame, prev_time = -1, -1.0
        for s in self.samples:
            if not (prev_frame < s.frame and prev_time < s.time_s <= self.duration_s):
                raise ValueError("Frame numbers and sample times must increase within the session")
            prev_frame, prev_time = s.frame, s.time_s
            if s.occupied_px is not None and s.occupied_px > s.road_px:
                raise ValueError("Occupied area exceeds road ROI")
            if self.kind == "SNAPSHOT" and (s.queue_m is not None or s.clearance):
                raise ValueError("Temporal labels require continuous video evidence")
            if s.clearance and not (
                s.time_s == s.clearance.green_s <= s.clearance.cleared_s <= self.duration_s
            ):
                raise ValueError("Clearance must start at this sample and end inside the clip")
        return self


class Manifest(Record):
    version: Literal[1]
    reviewed_on: date
    sessions: list[Session]


class Grant(Record):
    """Local record of the custodian's written grant for this reviewed session."""

    camera_id: Id
    session_id: Id
    reference: str
    license: str
    uses: set[Literal["store_redacted", "annotate", "evaluate", "train"]]


def text_digest(path: Path) -> str:
    return hashlib.sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()


def validate_splits(sessions: list[Session]) -> None:
    splits = {s: {"camera_ids": [r.camera_id for r in sessions if r.split == s]} for s in SPLITS}
    errors = check_disjoint_cameras({"splits": splits})
    if errors:
        raise ValueError(", ".join(errors))
    if len({s.session_id for s in sessions}) != len(sessions):
        raise ValueError("Repeated session ID")
    seen_frames: set[str] = set()
    parents: dict[str, str] = {}
    for session in sessions:
        if (
            session.parent_sha256
            and parents.setdefault(session.parent_sha256, session.split) != session.split
        ):
            raise ValueError("Parent clip appears across splits")
        for sample in session.samples:
            if sample.rgb_sha256 in seen_frames:
                raise ValueError("Duplicate frame content in pilot")
            seen_frames.add(sample.rgb_sha256)


def private_file(media: Path, name: str | None) -> Path:
    if not name or Path(name).name != name or "/" in name or "\\" in name or ":" in name:
        raise ValueError("Expected a local media filename")
    path = (media / name).resolve()
    if not path.is_relative_to(media.resolve()) or not path.is_file():
        raise ValueError("Missing or non-local reviewed media")
    return path


def run(
    manifest_path: Path = MANIFEST,
    *,
    evaluate: bool = False,
    grants_path: Path | None = None,
    comparison_rows: list[dict] | None = None,
) -> dict:
    digest = text_digest(manifest_path)
    if manifest_path.with_suffix(".sha256").read_text(encoding="ascii").strip() != digest:
        raise ValueError("Manifest SHA-256 mismatch")
    manifest = Manifest.model_validate_json(manifest_path.read_bytes())
    if manifest_path.resolve() == MANIFEST and any(
        p.is_file()
        and p.name
        not in {"manifest.json", "manifest.sha256", "DATASET_CARD.md", "ANNOTATION_GUIDE.md"}
        for p in MANIFEST.parent.rglob("*")
    ):
        raise ValueError("Unlisted file in the public metadata-only pilot release")
    validate_splits(manifest.sessions)
    sources = load_sources()
    if comparison_rows is not None:
        blocked = {
            key.casefold()
            for key, source in sources.items()
            if source.rights_status != "AUTHORIZED"
        }
        if any(
            s.mode == "HCMC_FIELD" and s.camera_id.casefold() in blocked for s in manifest.sessions
        ):
            raise ValueError("Registry references and replay cannot supply field training data")
        if len({s.mode for s in manifest.sessions}) > 1:
            raise ValueError("Keep field and fixture comparisons separate")
    grants = TypeAdapter(list[Grant]).validate_json(grants_path.read_bytes()) if grants_path else []
    if len({(g.camera_id, g.session_id) for g in grants}) != len(grants):
        raise ValueError("Duplicate dataset grant")
    media = manifest_path.parent / "media"
    reports: dict[str, dict] = {
        k: {"status": s.rights_status, "sessions": 0, "reviewed_frames": 0, "metrics": None}
        for k, s in sources.items()
    }
    by_source: dict[str, list[dict]] = {}
    for session in manifest.sessions:
        source = sources.get(session.camera_id)
        clip = None
        if session.mode == "DEMO_FIXTURE":
            if (
                not isinstance(source, LocalReplay)
                or session.parent_sha256 != source.sha256
                or session.license != "MIT"
                or session.kind != "VIDEO"
                or session.split != "test"
                or session.parent_file
                or any(s.image_file for s in session.samples)
            ):
                raise ValueError("Fixture must use the licensed registry replay")
            clip = replay_path(source, REGISTRY.parent).read_bytes()
            if hashlib.sha256(clip).hexdigest() != source.sha256:
                raise ValueError("Replay SHA-256 mismatch")
            # The reviewed T65 artifact is exactly one 12-frame, six-FPS session.
            if session.duration_s != 2:
                raise ValueError("Replay duration differs from the registered clip")
        else:
            grant = next(
                (
                    g
                    for g in grants
                    if (g.camera_id, g.session_id) == (session.camera_id, session.session_id)
                ),
                None,
            )
            if (
                not grant
                or grant.license != session.license
                or not {"store_redacted", "annotate", "evaluate"} <= grant.uses
                or (
                    (
                        session.split == "train"
                        or (session.split == "val" and comparison_rows is not None)
                    )
                    and "train" not in grant.uses
                )
            ):
                raise ValueError("Missing dataset grant for field session")
            if isinstance(source, LocalReplay) or media.resolve().is_relative_to(ROOT):
                raise ValueError("Keep field media in a private release outside the repository")
            if (
                session.kind == "VIDEO"
                and compute_file_sha256(private_file(media, session.parent_file))
                != session.parent_sha256
            ):
                raise ValueError("Redacted parent clip SHA-256 mismatch")
        profile = load_profile(session.camera_id)
        if (
            not profile
            or profile.roi_version != session.roi_version
            or profile.mode != ("DEMO_FIXTURE" if clip is not None else "AUTHORIZED_READ_ONLY")
            or text_digest(DIRECTORY / f"{session.camera_id}.json") != session.roi_sha256
        ):
            raise ValueError("Reviewed ROI mismatch")
        report = reports.setdefault(
            session.camera_id, {"sessions": 0, "reviewed_frames": 0, "metrics": None}
        )
        if clip is None:
            report["status"] = "AUTHORIZED_DATASET"
        report["sessions"] += 1
        report["reviewed_frames"] += len(session.samples)
        predictions = check_frames(
            session,
            profile,
            media,
            clip,
            comparison_rows is not None or (evaluate and session.split == "test"),
        )
        if comparison_rows is not None:
            comparison_rows.extend(predictions)
        if predictions and session.split == "test":
            by_source.setdefault(session.camera_id, []).extend(predictions)
    for key, rows in by_source.items():
        reports[key]["metrics"] = metrics(rows)
    return {
        "manifest_sha256": digest,
        "baseline": {
            "model_id": MODEL,
            "weights_sha256": json.loads((MODEL_DIR / "weights_manifest.json").read_bytes())[
                "camera_detectors"
            ][MODEL]["sha256"],
        }
        if evaluate
        else None,
        "split_frames": {
            s: sum(len(r.samples) for r in manifest.sessions if r.split == s) for s in SPLITS
        },
        "sources": reports,
    }


def check_frames(
    session: Session, profile: ROIProfile, media: Path, clip: bytes | None, infer: bool
) -> list[dict]:
    labels = {s.frame: s for s in session.samples}
    mask = road_mask(profile)
    road_pixels = int(mask.sum())
    detector, estimator = CameraPerception(), CameraCongestion()
    results = []
    # Replay inference includes the unlabeled context exactly as in the T69 baseline.
    indices = range(max(labels) + 1) if infer and clip is not None else labels.keys()
    for index in indices:
        label = labels.get(index)
        if clip is not None:
            frame = LocalReplayProvider.decode(clip, index)
            if (
                frame.replay_frame != index
                or frame.media_time_s is None
                or (label and abs(label.time_s - frame.media_time_s) > 1e-8)
            ):
                raise ValueError("Label falls outside the original replay frame or clock")
            image, stamp = frame.image, frame.media_time_s
        else:
            assert label is not None
            with Image.open(private_file(media, label.image_file)) as opened:
                opened.load()
                if (
                    opened.format != "PNG"
                    or opened.mode != "RGB"
                    or opened.info
                    or getattr(opened, "is_animated", False)
                ):
                    raise ValueError("Expected a metadata-scrubbed PNG field export")
                image = opened.convert("RGB")
            stamp = label.time_s
        if not profile.pose_matches(image):
            raise ValueError("Camera pose differs from the reviewed ROI")
        if label:
            if hashlib.sha256(image.tobytes()).hexdigest() != label.rgb_sha256:
                raise ValueError("Decoded RGB digest mismatch")
            if label.road_px != road_pixels or (
                label.queue_m is not None and not profile.metric_model
            ):
                raise ValueError("Label lacks matching road area or metric calibration")
            if clip is not None:
                # The T65 generator paints the moving rectangles with luma 220.
                occupied = int(((np.asarray(image)[:, :, 0] == 220) & mask).sum())
                if label.occupied_px != occupied or label.clearance is not None:
                    raise ValueError(
                        "Replay occupancy or clearance disagrees with fixture evidence"
                    )
        if not infer:
            continue
        captured = (
            session.captured_start + timedelta(seconds=stamp) if session.captured_start else None
        )
        observation = TrafficObservation(
            source_id=session.camera_id,
            source_type="REPLAY" if clip else session.kind,
            mode=profile.mode,
            roi_version=profile.roi_version,
            edge_id=profile.edge_id,
            calibration_version=profile.roi_version if profile.metric_model else None,
            captured_at=captured,
            ingested_at=None,
            media_time_s=stamp if clip else None,
        )
        obs = detector.process(observation, image, profile)
        if any("MODEL_" in flag or flag == "INFERENCE_FAILED" for flag in obs.quality_flags):
            raise RuntimeError("Evaluation requires the registered YOLO11s checkpoint and runtime")
        start = time.perf_counter_ns()
        estimate = estimator.estimate(obs, profile, "UNKNOWN" if clip else "FRESH")
        latency_ms = (time.perf_counter_ns() - start) / 1e6
        if label:
            results.append(
                {
                    "camera_id": session.camera_id,
                    "session_id": session.session_id,
                    "split": session.split,
                    "roi_version": session.roi_version,
                    "mode": session.mode,
                    "time_s": stamp,
                    "reason": estimate.reason,
                    "confidence": estimate.confidence,
                    "switch_margin": estimate.switch_margin,
                    "latency_ms": latency_ms,
                    "count": label.count,
                    "predicted_count": estimate.count,
                    "state": label.congestion,
                    "prediction": estimate.state,
                    "occupancy": label.occupied_px / road_pixels
                    if label.occupied_px is not None
                    else None,
                    "predicted_occupancy": estimate.occupancy_proxy,
                    "queue": label.queue_m,
                    "predicted_queue": estimate.queue_length_m,
                    "clearance": label.clearance.cleared_s - label.clearance.green_s
                    if label.clearance
                    else None,
                }
            )
    return results


def metrics(rows: list[dict]) -> dict:
    # UNKNOWN references have no supervised congestion class. Each metric has its own denominator.
    known = [r for r in rows if r["state"] != "UNKNOWN"]
    classification = score(known)
    result = {
        k: classification[k]
        for k in ("macro_f1_supported_states", "state_coverage", "confusion_matrix")
    }
    result.update({"test_frames": len(rows), "congestion_labels": len(known)})
    for key in ("count", "occupancy", "queue"):
        labels = [r for r in rows if r[key] is not None]
        errors = [
            abs(r[key] - r["predicted_" + key]) for r in labels if r["predicted_" + key] is not None
        ]
        result[key + "_labels"] = len(labels)
        result[key + "_coverage"] = len(errors) / len(labels) if labels else None
        result[key + "_mae"] = sum(errors) / len(errors) if errors else None
    result["clearance_labels"] = sum(r["clearance"] is not None for r in rows)
    result["clearance_mae_s"] = None  # The frozen perception baseline has no clearance predictor.
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument(
        "--grants", type=Path, help="Private custodian-reviewed dataset grant ledger"
    )
    parser.add_argument(
        "--evaluate", action="store_true", help="Run the frozen baseline on test sessions"
    )
    args = parser.parse_args()
    try:
        print(
            json.dumps(
                run(args.manifest, evaluate=args.evaluate, grants_path=args.grants), indent=2
            )
        )
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"Pilot validation failed: {exc}\n")


if __name__ == "__main__":
    main()
