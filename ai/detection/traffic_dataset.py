"""Versioned, local, permission-reviewed four-class traffic data for T89."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import yaml
from PIL import Image
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from ai.detection.camera_perception import CLASSES, MODEL_DIR

ROOT = MODEL_DIR.parent
DEFAULT = ROOT / "data/pilots/yolo_v2/manifest.json"
MIN_FRAMES = 300  # Lower end of the T70 collection target.
SPLITS = ("train", "val", "test")
Name = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]+$")]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Rect = tuple[int, int, int, int]


class Record(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, str_strip_whitespace=True, str_min_length=1
    )


def check_rect(rect: Rect, width: int, height: int):
    x, y, right, bottom = rect
    if not (0 <= x < right <= width and 0 <= y < bottom <= height):
        raise ValueError("Invalid or out-of-bounds pixel rectangle")


class Box(Record):
    label: Literal["motorcycle", "car", "bus", "truck"]
    xyxy: Rect
    occluded: bool


class Frame(Record):
    id: Name
    camera_id: Name
    session_id: Name
    captured_at: AwareDatetime
    source_mode: Literal["AUTHORIZED_FIELD", "LICENSED_PUBLIC"]
    license_ref: str
    training_allowed: bool
    evaluation_allowed: bool
    redaction_verified: bool
    annotator: Name
    reviewer: Name
    parent_sha256: Digest
    sha256: Digest
    roi: Rect
    lighting: Literal["day", "night", "unknown"]
    rain: bool | None
    boxes: list[Box]

    @model_validator(mode="after")
    def reviewed(self):
        if not self.redaction_verified or not self.evaluation_allowed:
            raise ValueError("Privacy and evaluation approval required")
        if self.annotator.casefold() == self.reviewer.casefold():
            raise ValueError("Independent annotation review required")
        if len({box.xyxy for box in self.boxes}) != len(self.boxes):
            raise ValueError("Duplicate vehicle box")
        return self


class Manifest(Record):
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    reviewed_on: date
    classes: list[str]
    splits: dict[Literal["train", "val", "test"], list[Frame]]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def image_for(base: Path, sample: Frame) -> Image.Image:
    path = (base / "images" / (sample.id + ".png")).resolve()
    if not path.is_relative_to(base.resolve()) or digest(path) != sample.sha256:
        raise ValueError(f"Image hash or location mismatch: {sample.id}")
    with Image.open(path, formats=["PNG"]) as original:
        if original.mode != "RGB" or original.getexif():
            raise ValueError("Expected redaction-reviewed RGB PNG without EXIF")
        check_rect(sample.roi, *original.size)
        crop = original.crop(sample.roi)
        crop.info.clear()
    if all(lo == hi for lo, hi in crop.getextrema()):
        raise ValueError("Uniform frame cannot be used as a traffic sample")
    for box in sample.boxes:
        check_rect(box.xyxy, *crop.size)
    return crop


def field_grants(path: Path | None) -> dict:
    if path is None:
        return {}
    from data.scripts.validate_hcmc_pilot import Grant

    if path.resolve().is_relative_to(ROOT):
        raise ValueError("Keep the field grant ledger outside Git")
    grants = TypeAdapter(list[Grant]).validate_json(path.read_bytes())
    ledger = {(g.camera_id, g.session_id): g for g in grants}
    if len(ledger) != len(grants):
        raise ValueError("Duplicate dataset grant")
    return ledger


def audit(path: Path = DEFAULT, grants_path: Path | None = None) -> tuple[Manifest, dict]:
    manifest = Manifest.model_validate_json(path.read_bytes())
    grants = field_grants(grants_path)
    if manifest.classes != list(CLASSES) or set(manifest.splits) != set(SPLITS):
        raise ValueError("Require frozen four-class order and train/val/test")
    blocked = {
        s["id"].casefold()
        for s in json.loads((ROOT / "data/cameras/registry.json").read_bytes())["sources"]
        if s["rights_status"] != "AUTHORIZED"
    }
    ids: set[str] = set()
    owners: dict[tuple[str, str], str] = {}
    thumbnails: list[np.ndarray] = []
    pixels = set()
    summary = {}
    gaps = []
    for split in SPLITS:
        rows = manifest.splits[split]
        counts = dict.fromkeys(CLASSES, 0)
        for row in rows:
            if row.camera_id.casefold() in blocked:
                raise ValueError("Blocked camera or synthetic source")
            if row.source_mode == "AUTHORIZED_FIELD":
                grant = grants.get((row.camera_id, row.session_id))
                required = {"store_redacted", "annotate", "evaluate"}
                if split != "test":
                    required.add("train")
                if (
                    not grant
                    or grant.reference != row.license_ref
                    or not required <= grant.uses
                    or path.resolve().is_relative_to(ROOT)
                ):
                    raise ValueError("Private dataset and matching field grant required")
            if split != "test" and not row.training_allowed:
                raise ValueError("Training permission required for model selection")
            if row.id.casefold() in ids:
                raise ValueError("Duplicate sample ID")
            ids.add(row.id.casefold())
            for key in ("camera_id", "session_id", "parent_sha256", "sha256"):
                group = (key, getattr(row, key).casefold())
                if owners.setdefault(group, split) != split:
                    raise ValueError(f"Split leakage: {key}")
            crop = image_for(path.parent, row)
            signature = (crop.size, hashlib.sha256(crop.tobytes()).digest())
            if signature in pixels:
                raise ValueError("Duplicate pixels")
            pixels.add(signature)
            thumb = np.asarray(
                crop.convert("L").resize((16, 16), Image.Resampling.BOX), dtype=np.int16
            )
            if any(np.abs(thumb - other).mean() <= 3 for other in thumbnails):
                raise ValueError(f"Near duplicate requires review: {row.id}")
            thumbnails.append(thumb)
            for box in row.boxes:
                counts[box.label] += 1
        summary[split] = {
            "frames": len(rows),
            "boxes": counts,
            "cameras": len({r.camera_id for r in rows}),
            "sessions": len({r.session_id for r in rows}),
            "day": sum(r.lighting == "day" for r in rows),
            "night": sum(r.lighting == "night" for r in rows),
            "rain": sum(r.rain is True for r in rows),
            "occluded_motorcycles": sum(
                b.occluded and b.label == "motorcycle" for r in rows for b in r.boxes
            ),
        }
        if not rows or not all(counts.values()):
            gaps.append(f"{split}: insufficient four-class coverage")
    if len(ids) < MIN_FRAMES:
        gaps.append(f"Fewer than {MIN_FRAMES} reviewed, distinct frames")
    return manifest, {
        "version": manifest.version,
        "manifest_sha256": digest(path),
        "splits": summary,
        "training_status": "BLOCKED_EXTERNAL" if gaps else "ELIGIBLE",
        "gaps": gaps,
    }


def prepare(base: Path, manifest: Manifest, dest: Path) -> Path:
    """Materialize privacy-reviewed crops and YOLO labels in a new private directory."""
    dest.mkdir(parents=True, exist_ok=False)
    # Held-out images stay in the private release, outside the trainer's dataset.
    for split in ("train", "val"):
        rows = manifest.splits[split]
        images, labels = dest / "images" / split, dest / "labels" / split
        images.mkdir(parents=True)
        labels.mkdir(parents=True)
        for row in rows:
            image = image_for(base, row)
            w, h = image.size
            image.save(images / (row.id + ".png"))
            lines = []
            for box in row.boxes:
                x, y, r, b = box.xyxy
                coords = ((x + r) / (2 * w), (y + b) / (2 * h), (r - x) / w, (b - y) / h)
                lines.append(str(CLASSES.index(box.label)) + " " + " ".join(map(str, coords)))
            (labels / (row.id + ".txt")).write_text("\n".join(lines), encoding="ascii")
    config = dest / "traffic.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "path": dest.resolve().as_posix(),
                "names": list(CLASSES),
                "train": "images/train",
                "val": "images/val",
            }
        ),
        encoding="utf8",
    )
    return config
