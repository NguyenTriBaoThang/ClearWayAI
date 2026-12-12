"""Calibrate one-sided residuals on measured SUMO episodes, then score untouched seeds."""

import argparse
import hashlib
import json
import math
from pathlib import Path

from ai.clearance.dispatch_prediction import (
    CALIBRATION,
    FEATURES,
    PLAN,
    QUEUE,
    ROOT,
    SEQUENCE,
    TABULAR,
    model_pins,
    point,
)
from ai.clearance.features import CATEGORICAL_FEATURES, NUMERICAL_FEATURES
from controller.mission.dispatch_forecast import blend_gps_speed

LABELS = ROOT / "simulation/experiments/dispatch_clearance_episodes.json"


def calibrate(path: Path) -> dict:
    data = json.loads(path.read_bytes())
    if data["source"] != "SUMO" or data["plan_id"] != PLAN:
        raise ValueError("Phase-confirmed SUMO observations required")
    episodes = data["episodes"]
    seeds = [e["seed"] for e in episodes]
    if sorted(seeds) != list(range(101, 141)):
        raise ValueError("Calibration requires the predefined disjoint calibration and test seeds")
    pins = model_pins()
    samples = [row for e in episodes if e["seed"] <= 124 for row in e["history"]]
    domain = {
        k: [min(r[k] for r in samples), max(r[k] for r in samples)] for k in NUMERICAL_FEATURES
    } | {k: sorted({r[k] for r in samples}) for k in CATEGORICAL_FEATURES}
    models = {}
    for model in (TABULAR, SEQUENCE, QUEUE):
        calibration_errors: list[float] = []
        test_errors: list[float] = []
        for e in episodes:
            label = e["last_rear_out_s"] - e["green_s"]
            if not 0 <= label <= 90 or len(e["history"]) != 5:
                raise ValueError("Incomplete green window")
            estimate = point(model, e["history"] if model == SEQUENCE else e["history"][-1:], pins)
            (calibration_errors if e["seed"] <= 124 else test_errors).append(label - estimate)
        n = len(calibration_errors)
        residual = max(0.0, sorted(calibration_errors)[math.ceil((n + 1) * 0.90) - 1])
        models[model] = {
            "residual_s": residual,
            "n_calibration": n,
            "n_test": len(test_errors),
            "test_mae_s": sum(abs(v) for v in test_errors) / len(test_errors),
            "test_upper_coverage": sum(v <= residual for v in test_errors) / len(test_errors),
        }
    probe_errors = []
    for episode in episodes:
        probe = episode["eta_probe"]
        distance = probe["remaining_m"]
        free_flow_s = distance / 16.67
        eta, spread = blend_gps_speed(distance, free_flow_s, 0.35 * free_flow_s, probe["speed_kmh"])
        actual = probe["arrived_s"] - episode["green_s"]
        probe_errors.append((episode["seed"], actual - eta, spread))
    startup_errors = sorted(error - spread for seed, error, spread in probe_errors if seed <= 124)
    startup_margin = max(0.0, startup_errors[math.ceil((len(startup_errors) + 1) * 0.9) - 1])
    test = [(error, spread) for seed, error, spread in probe_errors if seed > 124]
    return {
        "plan_id": PLAN,
        "source": "SUMO",
        "sumo_version": data["sumo_version"],
        "target_coverage": 0.90,
        "labels_sha256": hashlib.sha256(path.read_text(encoding="utf-8").encode()).hexdigest(),
        "model_sha256": pins,
        "feature_schema": FEATURES,
        "models": models,
        "eta_probe": {
            "n_test": len(test),
            "n_calibration": len(startup_errors),
            "startup_margin_s": startup_margin,
            "mae_s": sum(abs(e) for e, _ in test) / len(test),
            "raw_interval_coverage": sum(abs(e) <= s for e, s in test) / len(test),
            "interval_coverage": sum(-s <= e <= s + startup_margin for e, s in test) / len(test),
        },
        "domain": domain,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path, default=LABELS)
    parser.add_argument("--output", type=Path, default=CALIBRATION)
    args = parser.parse_args()
    result = calibrate(args.labels)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["models"], indent=2))
