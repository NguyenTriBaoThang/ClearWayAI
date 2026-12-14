"""Exercise T68 on the bundled clip on the T67 analytical grid, never a field survey."""

import base64
import io
import json

import numpy as np
from PIL import Image

from ai.calibration.camera_roi import ROIProfile, load_profile
from ai.detection.camera_perception import CameraPerception, TrafficObservation, road_mask
from ai.detection.yolo_detector import Detection
from ai.localization.observation_layer import ground_layer
from simulation.experiments.export_hcmc_twin import ROOT, observation

OUTPUT = ROOT / "apps/web/src/features/digital-twin/observationGrid.json"


def grid_profile():
    data = load_profile("clearway-road-replay").model_dump()
    data["survey"] = {
        "reference": "T67 analytical grid only, independent of SUMO and HCMC",
        "fit": [((0, 0), (0, 0)), ((60, 0), (30, 0)), ((60, 28), (30, 7)), ((0, 28), (0, 7))],
        "checks": [((12, 8), (6.03, 2.04)), ((40, 16), (20, 4))],
        "max_error_m": 0.06,
    }
    return ROIProfile.model_validate(data)


def grid_replay():
    clip = observation()
    profile = grid_profile()
    mask = road_mask(profile)

    def rectangles(image):
        # This detector is specific to the single bright block in the upper lane.
        # Its score is rectangular fill, not an estimate of vehicle-class accuracy.
        y, x = np.where((np.asarray(image.convert("L")) > 200) & mask)
        if not len(x):
            return []
        left, top, right, bottom = int(x.min()), int(y.min()), int(x.max()) + 1, int(y.max()) + 1
        score = len(x) / ((right - left) * (bottom - top))
        return [
            Detection(
                (
                    left / image.width,
                    top / image.height,
                    right / image.width,
                    bottom / image.height,
                ),
                score,
                0,
                "car",
            )
        ]

    pipeline = CameraPerception(rectangles)
    rows = []
    local_ids = {}
    for i, encoded in enumerate(clip["frames"]):
        image = Image.open(io.BytesIO(base64.b64decode(encoded))).convert("RGB")
        if not profile.pose_matches(image):
            raise ValueError("Pose changed")
        sample = TrafficObservation(
            source_id=clip["source_id"],
            mode=clip["mode"],
            source_type="REPLAY",
            media_time_s=i / clip["fps"],
            captured_at=None,
            ingested_at=None,
            roi_version=profile.roi_version,
            calibration_version=profile.roi_version,
            edge_id=profile.edge_id,
            model_id="fixture-bright-block",
        )
        obs = pipeline.process(sample, image, profile)
        layer = ground_layer(obs, profile, "grid", allow_tracks=True, stale=False)
        for track in layer["tracks"]:
            # Export stable clip-local indices independently of other tracker instances.
            track["id"] = local_ids.setdefault(track["id"], len(local_ids) + 1)
        rows.append(
            {"ground": layer, "occupancy": obs.occupancy_proxy, "count": sum(obs.counts.values())}
        )
    return {
        "source": clip["source_id"],
        "mode": clip["mode"],
        "review_date": clip["review_date"],
        "clip_sha256": clip["clip_sha256"],
        "roi_version": profile.roi_version,
        "fps": clip["fps"],
        "reference": profile.survey.reference,
        "check_errors_m": profile.metric_model["check_errors_m"],
        "frames": rows,
    }


if __name__ == "__main__":
    result = grid_replay()
    OUTPUT.write_text(
        json.dumps(result, allow_nan=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    print("T67 grid errors (m)", result["check_errors_m"])
    print("Visible tracks by frame", [len(row["ground"]["tracks"]) for row in result["frames"]])
