"""Read-only congestion estimates from one stream of reviewed T68 observations."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np

from ai.calibration.camera_roi import ROIProfile
from ai.calibration.homography import transform_points
from ai.detection.camera_perception import TrafficObservation, road_mask
from ai.tracking.trajectory import VirtualTripwire

STATES = ("FREE", "MODERATE", "HEAVY", "CRITICAL")
FLOW_WINDOW_S = 10.0


def surveyed_area(profile: ROIProfile) -> float | None:
    """Project row runs of the usable road mask as disjoint ground quadrilaterals."""
    if not profile.metric_model:
        return None
    mask = road_mask(profile)
    rows, ends = np.nonzero(np.diff(np.pad(mask, ((0, 0), (1, 1))), axis=1))
    y = rows[::2] - 0.5
    left, right = ends[::2] - 0.5, ends[1::2] - 0.5
    corners = np.stack(
        [
            np.column_stack((x, row))
            for x, row in [(left, y), (right, y), (right, y + 1), (left, y + 1)]
        ],
        axis=1,
    )
    matrix = np.asarray(profile.metric_model["homography"])
    flat = corners.reshape(-1, 2)
    denom = flat @ matrix[2, :2] + matrix[2, 2]
    if denom.min() <= 1e-9 and denom.max() >= -1e-9:
        return None
    quads = transform_points(matrix, flat).reshape(-1, 4, 2)
    x, y = quads[:, :, 0], quads[:, :, 1]
    area = float(
        abs((x * np.roll(y, -1, axis=1) - y * np.roll(x, -1, axis=1)).sum(axis=1)).sum() / 2
    )
    return area if math.isfinite(area) and area > 0 else None


@dataclass
class CongestionEstimate:
    freshness: str
    state: str = "UNKNOWN"
    reason: str = ""
    count: int | None = None
    density_veh_per_100m2: float | None = None
    visible_area_m2: float | None = None
    occupancy_proxy: float | None = None
    smoothed_occupancy: float | None = None
    confidence: float | None = None
    # Distance in occupancy units to the closest boundary that would switch state.
    switch_margin: float | None = None
    uncertainty: str = "UNASSESSED"
    speed_kmh: float | None = None
    queue_length_m: float | None = None
    flow_vph: float | None = None
    threshold_reference: str | None = None


class CameraCongestion:
    def __init__(self) -> None:
        self.profile: ROIProfile | None = None
        self.area: float | None = None
        self.reset()

    def reset(self) -> None:
        self.stamp: float | None = None
        self.last: CongestionEstimate | None = None
        self.last_input: TrafficObservation | None = None
        self.smoothed: float | None = None
        self.level: int | None = None
        self.wire: VirtualTripwire | None = None
        self.window_start = 0.0
        self.crossings: deque[float] = deque()
        self.last_seen: dict[int, float] = {}

    def _flow(self, obs: TrafficObservation, profile: ROIProfile, stamp: float) -> float | None:
        tracks = obs.trajectories
        if (
            obs.source_type != "VIDEO"
            or obs.temporal_status != "TRACKING"
            or tracks is None
            or len(tracks) != sum((obs.counts or {}).values())
            or self.stamp is None
            or not 0 < stamp - self.stamp <= 0.200001
        ):
            self.wire = None
            return None
        if self.wire is None:
            w, h = profile.image_size
            a, b = [((x + 0.5) / w, (y + 0.5) / h) for x, y in profile.geometry.stop_line]
            self.wire = VirtualTripwire("reviewed stop line", a, b)
            self.window_start = self.stamp
            self.crossings.clear()
            self.last_seen.clear()
        for path in tracks:
            self.last_seen[path.track_id] = stamp
            if len(path.points) < 2:
                self.wire = None
                return None
            prev, curr = path.points[-2:]
            if abs(prev[0] - self.stamp) >= 1e-5 or abs(curr[0] - stamp) >= 1e-5:
                self.wire = None
                return None
            if self.wire.check_crossing(path.track_id, path.label, prev[1:], curr[1:]):
                self.crossings.append(stamp)
        # ByteTrack expires lost IDs after 30 frames (at most six seconds here).
        for track_id in [i for i, seen in self.last_seen.items() if stamp - seen > FLOW_WINDOW_S]:
            self.wire.crossed_track_ids.discard(track_id)
            del self.last_seen[track_id]
        while self.crossings and self.crossings[0] <= stamp - FLOW_WINDOW_S:
            self.crossings.popleft()
        if stamp - self.window_start < FLOW_WINDOW_S - 1e-6:
            return None
        return len(self.crossings) * 3600 / FLOW_WINDOW_S

    def estimate(
        self, obs: TrafficObservation, profile: ROIProfile | None, freshness: str
    ) -> CongestionEstimate:
        replay = obs.source_type == "REPLAY"
        stamp = (
            obs.media_time_s if replay else obs.captured_at.timestamp() if obs.captured_at else None
        )
        out = CongestionEstimate(
            "REPLAY_TIME" if replay and stamp is not None and freshness != "STALE" else freshness
        )
        if (
            obs.quality != "USABLE"
            or profile is None
            or profile.camera_id != obs.source_id
            or obs.mode != profile.mode
            or obs.roi_version != profile.roi_version
            or obs.counts is None
            or obs.occupancy_proxy is None
        ):
            self.reset()
            out.reason = ", ".join(obs.quality_flags) or "NO_REVIEWED_OBSERVATION"
            return out
        if stamp is None or out.freshness not in {"FRESH", "REPLAY_TIME"}:
            self.reset()
            out.reason = "STALE" if freshness == "STALE" else "FRESHNESS_UNKNOWN"
            return out
        if self.profile != profile:
            self.reset()
            self.profile = profile
            self.area = surveyed_area(profile)
        if self.last_input is obs and self.last is not None:
            return self.last
        if self.stamp is not None and (stamp <= self.stamp or stamp - self.stamp > 10):
            self.reset()
        out.count = sum(obs.counts.values())
        out.occupancy_proxy = obs.occupancy_proxy
        if self.area and obs.calibration_version == profile.roi_version:
            out.visible_area_m2 = self.area
            out.density_veh_per_100m2 = 100 * out.count / self.area
        if out.visible_area_m2 and obs.source_type == "VIDEO" and obs.temporal_status == "TRACKING":
            out.speed_kmh, out.queue_length_m = obs.speed_kmh, obs.queue_length_m
            out.flow_vph = self._flow(obs, profile, stamp)
        else:
            self.wire = None
        policy = profile.congestion
        out.confidence = obs.mean_confidence
        if policy is None or policy.model_id != obs.model_id:
            out.reason = "NO_REVIEWED_LOAD_BANDS"
        elif out.confidence is None or out.confidence < policy.min_confidence:
            out.reason = "INSUFFICIENT_DETECTION_CONFIDENCE"
        else:
            thresholds = policy.occupancy_bands
            if self.smoothed is None or self.stamp is None:
                self.smoothed = obs.occupancy_proxy
                self.level = sum(self.smoothed >= t for t in thresholds)
            else:
                # A two-second half-life gives the same decay at different sample rates.
                weight = 1 - 0.5 ** ((stamp - self.stamp) / 2)
                self.smoothed += weight * (obs.occupancy_proxy - self.smoothed)
                level = self.level or 0
                while level < 3 and self.smoothed >= thresholds[level] + policy.hysteresis:
                    level += 1
                while level > 0 and self.smoothed < thresholds[level - 1] - policy.hysteresis:
                    level -= 1
                self.level = level
            out.state = STATES[self.level or 0]
            level = self.level or 0
            boundaries = []
            if level > 0:
                boundaries.append(thresholds[level - 1] - policy.hysteresis)
            if level < 3:
                boundaries.append(thresholds[level] + policy.hysteresis)
            out.switch_margin = min(abs(self.smoothed - edge) for edge in boundaries)
            out.uncertainty = (
                "NEAR_SWITCH" if out.switch_margin <= policy.hysteresis else "AWAY_FROM_SWITCH"
            )
            out.reason = "REVIEWED_OCCUPANCY_BANDS"
            out.smoothed_occupancy = self.smoothed
        if policy:
            out.threshold_reference = policy.reference
        if out.state == "UNKNOWN":
            self.smoothed = self.level = None
        self.stamp, self.last, self.last_input = stamp, out, obs
        return out
