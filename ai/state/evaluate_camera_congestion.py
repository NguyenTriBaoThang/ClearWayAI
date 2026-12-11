"""Evaluate the installed detector and congestion estimator on the labeled T65 replay."""

import hashlib
import json
from pathlib import Path

from ai.calibration.camera_roi import load_profile
from ai.detection.camera_perception import CameraPerception, TrafficObservation
from ai.state.camera_congestion import STATES, CameraCongestion
from apps.api.src.camera_providers import LocalReplayProvider

DATA = Path(__file__).resolve().parents[2] / "data/cameras"


def score(rows: list[dict]) -> dict:
    labels = (*STATES, "UNKNOWN")
    matrix = {actual: dict.fromkeys(labels, 0) for actual in STATES}
    errors = []
    for row in rows:
        matrix[row["state"]][row["prediction"]] += 1
        if row["count"] is not None and row["predicted_count"] is not None:
            errors.append(abs(row["count"] - row["predicted_count"]))
    f1 = []
    for state in STATES:
        support = sum(matrix[state].values())
        if support:
            predicted = sum(matrix[s][state] for s in STATES)
            f1.append(2 * matrix[state][state] / (support + predicted))
    count_labels = sum(r["count"] is not None for r in rows)
    return {
        "samples": len(rows),
        "count_mae": sum(errors) / len(errors) if errors else None,
        "count_coverage": len(errors) / count_labels if count_labels else None,
        "macro_f1_supported_states": sum(f1) / len(f1) if f1 else None,
        "state_coverage": sum(r["prediction"] in STATES for r in rows) / len(rows)
        if rows
        else None,
        "confusion_matrix": matrix if rows else None,
    }


def evaluate() -> dict:
    manifest = json.loads((DATA / "congestion_holdout.json").read_bytes())
    clip = (DATA / "traffic_replay.y4m").read_bytes()
    if hashlib.sha256(clip).hexdigest() != manifest["clip_sha256"]:
        raise ValueError("Replay differs from the reviewed holdout")
    profile = load_profile(manifest["source_id"])
    if (
        profile is None
        or profile.roi_version != manifest["roi_version"]
        or profile.mode != manifest["mode"]
    ):
        raise ValueError("Holdout requires the labeled ROI and mode")
    labels = {row["frame"]: row for row in manifest["samples"]}
    detector, estimator = CameraPerception(), CameraCongestion()
    results = []
    for index in range(max(labels) + 1):
        frame = LocalReplayProvider.decode(clip, index)
        if frame.replay_frame != index:
            raise ValueError("Holdout frame is outside the original clip")
        obs = TrafficObservation(
            source_id=profile.camera_id,
            source_type="REPLAY",
            mode=profile.mode,
            roi_version=profile.roi_version,
            media_time_s=frame.media_time_s,
            captured_at=None,
            ingested_at=None,
        )
        if not profile.pose_matches(frame.image):
            raise ValueError("Holdout ROI pose changed")
        obs = detector.process(obs, frame.image, profile)
        if any("MODEL_" in flag or flag == "INFERENCE_FAILED" for flag in obs.quality_flags):
            raise RuntimeError("Evaluation requires the verified YOLO11s checkpoint and runtime")
        estimate = estimator.estimate(obs, profile, "UNKNOWN")
        if index in labels:
            results.append(
                {
                    **labels[index],
                    "media_time_s": frame.media_time_s,
                    "predicted_count": estimate.count,
                    "prediction": estimate.state,
                    "reason": estimate.reason,
                }
            )
    return {
        "source_id": profile.camera_id,
        "mode": profile.mode,
        "model_id": obs.model_id,
        "roi_version": profile.roi_version,
        "samples": results,
        "overall": score(results),
        "slices": {
            tag: score([r for r in results if tag in r["slices"]])
            for tag in ("motorcycle", "night", "rain")
        },
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
