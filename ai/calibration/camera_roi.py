"""Reviewed image-space coverage and pose checks for V2 camera observations."""

from __future__ import annotations

import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal

import numpy as np
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ai.calibration.homography import validate_survey
from controller.routing.gis_router import HCMCRoadGraph
from simulation.sumo.network_spec import CORRIDOR_EDGES

DIRECTORY = Path(__file__).resolve().parents[2] / "data/calibration/v2"
Point = tuple[int, int]
Box = tuple[int, int, int, int]
Pair = tuple[Point, tuple[float, float]]


def _turn(a: Point, b: Point, c: Point) -> int:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def validate_polygon(points: list[Point]) -> None:
    if not 3 <= len(points) <= 128 or len(set(points)) != len(points):
        raise ValueError("A polygon requires 3–128 distinct vertices")
    edges = list(zip(points, points[1:] + points[:1], strict=True))
    if not sum(a[0] * b[1] - b[0] * a[1] for a, b in edges):
        raise ValueError("Polygon has zero area")
    for i, (a, b) in enumerate(edges):
        for j, (c, d) in enumerate(edges[i + 1 :], i + 1):
            if j == i + 1 or (i == 0 and j == len(points) - 1):
                continue
            overlap = all(
                max(min(a[k], b[k]), min(c[k], d[k])) <= min(max(a[k], b[k]), max(c[k], d[k]))
                for k in (0, 1)
            )
            if (
                overlap
                and _turn(a, b, c) * _turn(a, b, d) <= 0
                and _turn(c, d, a) * _turn(c, d, b) <= 0
            ):
                raise ValueError("Polygon edges intersect")


class Geometry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    road_surface: list[Point]
    stop_line: tuple[Point, Point]
    downstream: list[Point]
    static_masks: list[list[Point]]

    @model_validator(mode="after")
    def check_shapes(self):
        for polygon in [self.road_surface, self.downstream, *self.static_masks]:
            validate_polygon(polygon)
        if self.stop_line[0] == self.stop_line[1]:
            raise ValueError("Stop line needs two distinct endpoints")
        return self


def patch_signature(image: Image.Image, box: Box) -> list[int]:
    patch = image.crop(box).convert("L").resize((8, 8), Image.Resampling.BILINEAR)
    return np.asarray(patch).ravel().tolist()


class Anchor(BaseModel):
    box: Box
    signature: list[int] = Field(min_length=64, max_length=64)


class Survey(BaseModel):
    reference: str = Field(min_length=1)
    fit: list[Pair] = Field(min_length=4, max_length=128)
    checks: list[Pair] = Field(min_length=1, max_length=128)
    max_error_m: float = Field(gt=0, allow_inf_nan=False)


class CongestionThresholds(BaseModel):
    """Load bands reviewed for this camera geometry and detector."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    model_id: str
    reference: str = Field(min_length=1)
    occupancy_bands: tuple[float, float, float]
    hysteresis: float = Field(gt=0)
    min_confidence: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def ordered_bands(self):
        edges = (0, *self.occupancy_bands, 1)
        if any(b - a <= 2 * self.hysteresis for a, b in zip(edges, edges[1:], strict=False)):
            raise ValueError("Load bands must be ordered and wider than the hysteresis margins")
        return self


@lru_cache(maxsize=1)
def directed_edges() -> tuple[set[str], set[str]]:
    graph = HCMCRoadGraph()
    return set(graph.edges), {e.edge_id for e in CORRIDOR_EDGES}


class ROIProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    camera_id: str = Field(pattern=r"^[a-zA-Z0-9_-]+$")
    roi_version: int = Field(ge=1)
    reviewed_at: datetime
    source_reference: str = Field(min_length=1)
    mode: Literal["DEMO_FIXTURE", "AUTHORIZED_READ_ONLY"]
    image_size: Point
    edge_id: str
    direction: Literal["EB", "WB", "NB", "SB"]
    direction_evidence: str = Field(min_length=1)
    geometry: Geometry
    anchors: list[Anchor] = Field(min_length=2, max_length=12)
    survey: Survey | None = None
    metric_model: dict | None = None
    congestion: CongestionThresholds | None = None

    @model_validator(mode="after")
    def validate_review(self):
        w, h = self.image_size
        if self.reviewed_at.tzinfo is None or min(w, h) < 2:
            raise ValueError("A dated review and valid image size are required")
        gis, sumo = directed_edges()
        if self.edge_id not in (sumo if self.mode == "DEMO_FIXTURE" else gis):
            raise ValueError("Unknown directed edge for the selected network")
        g = self.geometry
        points = [
            *g.road_surface,
            *g.downstream,
            *g.stop_line,
            *(p for m in g.static_masks for p in m),
        ]
        if self.survey:
            points.extend(p for p, _ in [*self.survey.fit, *self.survey.checks])
        if any(not (0 <= x < w and 0 <= y < h) for x, y in points):
            raise ValueError("Coordinates outside the reviewed image")
        for i, anchor in enumerate(self.anchors):
            x, y, r, b = anchor.box
            if not (0 <= x < r <= w and 0 <= y < b <= h and min(r - x, b - y) >= 4):
                raise ValueError("Invalid static anchor box")
            if (
                min(anchor.signature) < 0
                or max(anchor.signature) > 255
                or np.std(anchor.signature) < 5
            ):
                raise ValueError("Static anchor lacks image contrast")
            if any(
                max(x, a.box[0]) < min(r, a.box[2]) and max(y, a.box[1]) < min(b, a.box[3])
                for a in self.anchors[:i]
            ):
                raise ValueError("Select separate static anchors")
        if self.survey:
            self.metric_model = validate_survey(
                self.survey.fit, self.survey.checks, self.survey.max_error_m
            )
            row = self.metric_model["homography"][2]
            denominators = [row[0] * x + row[1] * y + row[2] for x, y in points]
            if min(denominators) <= 1e-9 and max(denominators) >= -1e-9:
                raise ValueError("Reviewed regions cross the projection horizon")
        elif self.metric_model is not None:
            raise ValueError("Metric model requires independent survey evidence")
        return self

    def pose_matches(self, image: Image.Image) -> bool:
        if image.size != self.image_size:
            return False
        for anchor in self.anchors:
            current = np.array(patch_signature(image, anchor.box), dtype=float)
            expected = np.array(anchor.signature, dtype=float)
            if current.std() < 5 or np.corrcoef(current, expected)[0, 1] < 0.85:
                return False
        return True


@lru_cache(maxsize=32)
def _parse_profile(data: bytes) -> ROIProfile:
    return ROIProfile.model_validate_json(data)


def load_profile(camera_id: str) -> ROIProfile | None:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", camera_id):
        return None
    try:
        profile = _parse_profile((DIRECTORY / f"{camera_id}.json").read_bytes())
        return profile if profile.camera_id == camera_id else None
    except (OSError, ValueError, np.linalg.LinAlgError):
        return None


def coverage(profile: ROIProfile | None, active: bool, reason: str) -> dict:
    return {
        "roi_version": profile.roi_version if profile else 0,
        "reviewed_at": profile.reviewed_at if profile else None,
        "source_reference": profile.source_reference if profile else None,
        "calibration_version": profile.roi_version
        if active and profile and profile.metric_model
        else None,
        "status": ("METRIC" if profile and profile.metric_model else "PROXY_ONLY")
        if active and profile
        else "UNKNOWN",
        "reason": reason,
        "edge_id": profile.edge_id if active and profile else None,
        "direction": profile.direction if active and profile else None,
        "image_size": profile.image_size if active and profile else None,
        "geometry": profile.geometry.model_dump() if active and profile else None,
        "metric_model": profile.metric_model if active and profile else None,
        "available_proxies": ["count", "occupancy_proxy"] if active and profile else [],
    }
