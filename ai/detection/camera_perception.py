"""Vehicle-only observations on native camera frames and reviewed road regions."""

from __future__ import annotations

import hashlib
import json
import math
import threading
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal
from uuid import uuid4

import numpy as np
from PIL import Image, ImageDraw
from pydantic import BaseModel, computed_field

from ai.calibration.camera_roi import ROIProfile
from ai.calibration.homography import transform_points
from ai.detection.yolo_detector import Detection, YOLOInferenceEngine
from ai.tracking.byte_tracker import ByteTracker

CLASSES = ("motorcycle", "car", "bus", "truck")
MODEL = "yolo11s-coco"
MODEL_DIR = Path(__file__).resolve().parents[2] / "models"
_model_lock = threading.Lock()


class ModelUnavailable(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _load_detector():
    manifest = json.loads((MODEL_DIR / "weights_manifest.json").read_text(encoding="utf-8"))
    entry = manifest["camera_detectors"][MODEL]
    path = MODEL_DIR / entry["filename"]
    if not path.is_file() or path.stat().st_size != entry["size_bytes"]:
        raise ModelUnavailable("MODEL_UNAVAILABLE")
    if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
        raise ModelUnavailable("MODEL_INTEGRITY_ERROR")
    return YOLOInferenceEngine(path, model_architecture=entry["architecture"])


def detect(image: Image.Image) -> list[Detection]:
    with _model_lock:
        try:
            # Ultralytics treats numpy input as BGR. Use the model's own class vocabulary.
            engine = _load_detector()
            if not engine.is_real_model_loaded:
                raise ModelUnavailable("MODEL_RUNTIME_UNAVAILABLE")
            bgr = np.asarray(image.convert("RGB"))[:, :, ::-1].copy()
            result = engine.predict(bgr, class_names=CLASSES)
        except ModelUnavailable:
            raise
        except (ImportError, OSError, RuntimeError, ValueError, KeyError) as exc:
            raise ModelUnavailable("INFERENCE_FAILED") from exc
        if result.provenance != "YOLO_INFERENCE":
            raise ModelUnavailable("MODEL_UNAVAILABLE")
        return result.detections


class VehicleBox(BaseModel):
    label: Literal["motorcycle", "car", "bus", "truck"]
    bbox: tuple[float, float, float, float]
    confidence: float


class VehiclePath(BaseModel):
    track_id: int
    label: str
    # Sample clock seconds and normalized ground-contact pixel coordinates.
    points: list[tuple[float, float, float]]
    speed_kmh: float | None = None


class TrafficObservation(BaseModel):
    source_id: str
    source_type: str
    mode: str
    captured_at: datetime | None
    ingested_at: datetime | None
    media_time_s: float | None = None
    roi_version: int
    edge_id: str | None = None
    calibration_version: int | None = None
    model_id: str = MODEL
    quality: Literal["USABLE", "UNKNOWN"] = "UNKNOWN"
    quality_flags: list[str] = []
    temporal_status: Literal[
        "UNAVAILABLE", "SINGLE_IMAGE", "MISSING_TIMESTAMP", "CADENCE_UNVERIFIED", "TRACKING"
    ] = "UNAVAILABLE"
    counts: dict[str, int] | None = None
    occupancy_proxy: float | None = None
    mean_confidence: float | None = None
    boxes: list[VehicleBox] | None = None
    trajectories: list[VehiclePath] | None = None
    speed_kmh: float | None = None
    queue_length_m: float | None = None
    flow_vph: float | None = None
    wait_s: float | None = None

    @computed_field
    def metric_availability(self) -> dict[str, bool]:
        return {
            key: getattr(self, key) is not None
            for key in (
                "counts",
                "occupancy_proxy",
                "mean_confidence",
                "trajectories",
                "speed_kmh",
                "queue_length_m",
                "flow_vph",
                "wait_s",
            )
        }


def visibility_flags(image: Image.Image, conditions: tuple[str, ...]) -> list[str]:
    flags = set(conditions).intersection({"RAIN", "DARK", "OCCLUDED"})
    gray = np.asarray(image.convert("L").resize((64, 48), Image.Resampling.BOX))
    if np.percentile(gray, 95) < 32:
        flags.add("DARK")
    if gray.std() < 4 or (gray >= 250).mean() > 0.9:
        flags.add("LOW_VISIBILITY")
    return sorted(flags)


def road_mask(profile: ROIProfile) -> np.ndarray:
    g = profile.geometry
    mask = Image.new("1", profile.image_size)
    road = ImageDraw.Draw(mask)
    road.polygon(g.road_surface, fill=1)
    for polygon in g.static_masks:
        road.polygon(polygon, fill=0)
    usable = np.asarray(mask)
    if not usable.any():
        raise ValueError("EMPTY_ROI")
    return usable


def road_detections(image: Image.Image, profile: ROIProfile, detections: list[Detection]):
    w, h = image.size
    usable = road_mask(profile)
    occupied = np.zeros_like(usable)
    selected = []
    for det in detections:
        if det.class_name not in CLASSES:
            continue
        if (
            not all(math.isfinite(v) for v in (*det.bbox, det.confidence))
            or not 0 <= det.confidence <= 1
        ):
            raise ValueError("INVALID_DETECTION")
        left, top, right, bottom = np.clip(det.bbox, 0, 1).tolist()
        if right <= left or bottom <= top:
            continue
        x = min(w - 1, int((left + right) * w / 2))
        y = max(0, math.ceil(bottom * h) - 1)
        if usable[y, x]:
            selected.append(
                Detection((left, top, right, bottom), det.confidence, det.class_id, det.class_name)
            )
            occupied[int(top * h) : math.ceil(bottom * h), int(left * w) : math.ceil(right * w)] = (
                True
            )
    return selected, float(np.count_nonzero(occupied & usable) / usable.sum())


class CameraPerception:
    """Tracking state belongs to one camera and one continuous sequence of usable samples."""

    def __init__(self, detector=detect):
        self.detector = detector
        self.reset()

    def reset(self):
        self.session_id = uuid4().hex
        self.source: tuple[str, str, str] | None = None
        self.tracker = ByteTracker()
        self.last_time: float | None = None
        self.version = 0

    def process(
        self,
        obs: TrafficObservation,
        image: Image.Image,
        profile: ROIProfile,
        conditions: tuple[str, ...] = (),
    ) -> TrafficObservation:
        obs.quality_flags = visibility_flags(image, conditions)
        if obs.quality_flags:
            self.reset()
            return obs
        try:
            vehicles, ratio = road_detections(image, profile, self.detector(image))
        except (ModelUnavailable, ValueError) as exc:
            obs.quality_flags = [str(exc)]
            self.reset()
            return obs
        obs.quality = "USABLE"
        obs.boxes = [
            VehicleBox(label=d.class_name, bbox=d.bbox, confidence=d.confidence) for d in vehicles
        ]
        obs.counts = {label: sum(d.class_name == label for d in vehicles) for label in CLASSES}
        obs.mean_confidence = (
            sum(d.confidence for d in vehicles) / len(vehicles) if vehicles else None
        )
        obs.occupancy_proxy = ratio
        if obs.source_type == "SNAPSHOT":
            obs.temporal_status = "SINGLE_IMAGE"
            self.reset()
            return obs
        stamp = (
            obs.media_time_s
            if obs.source_type == "REPLAY"
            else (obs.captured_at.timestamp() if obs.captured_at else None)
        )
        if stamp is None:
            obs.temporal_status = "MISSING_TIMESTAMP"
            self.reset()
            return obs
        continuous = (
            self.version == profile.roi_version
            and self.source == (obs.source_id, obs.source_type, obs.mode)
            and self.last_time is not None
            and 0 < stamp - self.last_time <= 0.200001
        )
        if not continuous:
            self.reset()
        self.source = (obs.source_id, obs.source_type, obs.mode)
        self.version, self.last_time = profile.roi_version, stamp
        tracks = self.tracker.update(vehicles, self.tracker.frame_count + 1, stamp)
        self.tracker.removed_stracks.clear()
        if not continuous:
            obs.temporal_status = "CADENCE_UNVERIFIED"
            return obs
        obs.temporal_status = "TRACKING"
        obs.trajectories = []
        queue_distances = []
        speeds = []
        size = np.array(image.size)
        model = profile.metric_model
        downstream = None
        for track in tracks:
            points = [(t, cx, box[3]) for t, cx, _, box in track.history[-30:]]
            for i in range(len(points) - 1, 0, -1):
                if points[i][0] - points[i - 1][0] > 0.200001:
                    points = points[i:]
                    break
            path = VehiclePath(track_id=track.track_id, label=track.class_name, points=points)
            obs.trajectories.append(path)
            # Do not bridge lost/reacquired tracks, or estimate a speed from a single interval.
            recent = [p for p in points if stamp - p[0] <= 1.0]
            if not model or len(recent) < 3 or recent[-1][0] - recent[0][0] < 0.3:
                continue
            hmat = np.asarray(model["homography"])
            contacts = np.clip(
                np.asarray([recent[0][1:], recent[-1][1:]]) * size - 0.5, 0, size - 1
            )
            a, b = transform_points(hmat, contacts)
            path.speed_kmh = float(np.linalg.norm(b - a) * 3.6 / (recent[-1][0] - recent[0][0]))
            speeds.append(path.speed_kmh)
            if path.speed_kmh <= 3:
                # Exclude the downstream polygon before measuring distance to the stop line.
                if downstream is None:
                    downstream = Image.new("1", image.size)
                    ImageDraw.Draw(downstream).polygon(profile.geometry.downstream, fill=1)
                if not downstream.getpixel(tuple(np.rint(contacts[-1]).astype(int))):
                    p, q = transform_points(hmat, np.asarray(profile.geometry.stop_line))
                    v = q - p
                    queue_distances.append(
                        float(abs(v[0] * (p - b)[1] - v[1] * (p - b)[0]) / np.linalg.norm(v))
                    )
        if speeds and len(speeds) == len(vehicles):
            obs.speed_kmh = sum(speeds) / len(speeds)
            obs.queue_length_m = max(queue_distances, default=0.0)
        return obs
