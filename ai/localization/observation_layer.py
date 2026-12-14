"""Project only visible, contemporaneous T68 contacts onto a reviewed camera-local plane."""

from __future__ import annotations

import math

import numpy as np

from ai.calibration.camera_roi import ROIProfile
from ai.calibration.homography import transform_points
from ai.detection.camera_perception import TrafficObservation, road_mask


def _visible(mask, start, end):
    """Don't draw a chord through an excluded part of the image."""
    n = max(1, math.ceil(np.max(np.abs(end - start)) * 2))
    pixels = np.rint(np.linspace(start, end, n + 1)).astype(int)
    return mask[pixels[:, 1], pixels[:, 0]].all()


def ground_layer(
    obs: TrafficObservation,
    profile: ROIProfile | None,
    session: str,
    *,
    allow_tracks: bool,
    stale: bool,
) -> dict:
    """Frame confidence remains the detector mean, separate from spatial error."""
    stamp = (
        obs.media_time_s
        if obs.source_type == "REPLAY"
        else obs.captured_at.timestamp()
        if obs.captured_at and obs.captured_at.tzinfo
        else None
    )
    layer: dict = {
        "status": "BLOCKED_DATA",
        "clock_s": stamp,
        "tracks": [],
        "check_rmse_m": None,
    }
    if stale:
        return {**layer, "status": "STALE"}
    if "OCCLUDED" in obs.quality_flags:
        return {**layer, "status": "OCCLUDED"}
    if obs.quality != "USABLE" or obs.quality_flags:
        return {**layer, "status": "UNAVAILABLE"}
    if obs.source_type == "SNAPSHOT":
        return {**layer, "status": "AGGREGATE_ONLY"}
    if (
        not profile
        or not profile.metric_model
        or profile.camera_id != obs.source_id
        or profile.mode != obs.mode
        or profile.roi_version != obs.roi_version
        or obs.calibration_version != profile.roi_version
        or obs.edge_id != profile.edge_id
        or obs.source_type not in {"REPLAY", "VIDEO"}
        or stamp is None
        or not math.isfinite(stamp)
        or not session
    ):
        return layer
    if not allow_tracks:
        return {**layer, "status": "AGGREGATE_ONLY"}
    model = profile.metric_model
    layer["check_rmse_m"] = model["check_rmse_m"]
    if obs.temporal_status != "TRACKING":
        return {**layer, "status": "WAITING"}
    matrix = np.asarray(model["homography"])
    size = np.array(profile.image_size)
    mask = road_mask(profile)

    def project(polygon):
        return transform_points(matrix, np.asarray(polygon, dtype=float)).tolist()

    layer.update(
        status="TRACKING",
        plane="CAMERA_LOCAL_M",
        boundary=project(profile.geometry.road_surface),
        masks=[project(mask) for mask in profile.geometry.static_masks],
        stop=project(profile.geometry.stop_line),
    )
    for track in obs.trajectories or []:
        if not track.points or track.points[-1][0] != stamp:
            continue
        contacts: list[np.ndarray] = []
        times: list[float] = []
        for time, u, v in reversed(track.points):
            if (
                not all(math.isfinite(value) for value in (time, u, v))
                or not (0 <= u <= 1 and 0 <= v <= 1)
                or stamp - time > 1
                or (times and not 0 < times[-1] - time <= 0.200001)
            ):
                break
            pixel = np.clip(np.asarray([u, v]) * size - 0.5, 0, size - 1)
            if not _visible(mask, contacts[-1] if contacts else pixel, pixel):
                break
            contacts.append(pixel)
            times.append(time)
        if len(contacts) < 2:
            continue
        path = project(contacts[::-1])
        # A sensitivity estimate, not a statistical confidence interval. Include
        # half a pixel of quantization on each axis and the worst held-out error.
        corners = np.clip(
            contacts[0] + np.array([[-0.5, -0.5], [-0.5, 0.5], [0.5, -0.5], [0.5, 0.5]]),
            0,
            size - 1,
        )
        radius = max(model["check_errors_m"]) + max(
            math.dist(p, path[-1]) for p in project(corners)
        )
        layer["tracks"].append(
            {
                "id": f"{obs.source_id}/{session}/{track.track_id}",
                "points": path,
                "times_s": times[::-1],
                "radius_m": radius,
            }
        )
    return layer
