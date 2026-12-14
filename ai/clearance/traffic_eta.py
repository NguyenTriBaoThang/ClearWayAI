"""T93. Reproduce the SUMO probe ETA model and a directed routing replay."""

import hashlib
import json
import math
from pathlib import Path

from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from controller.routing.gis_router import HCMCRoadGraph
from controller.routing.traffic_route import EdgeTraffic, compare

ROOT = Path(__file__).resolve().parents[2]
LABELS = ROOT / "simulation/experiments/dispatch_clearance_episodes.json"
MODEL = ROOT / "models/clearance/plan_v2/eta_regression.json"
REPLAY = ROOT / "docs/v2/task-reports/T93-routing.json"
FEATURES = ("remaining_m", "speed_kmh", "queued_vehicle_count", "motorcycle_ratio")


def predict(model, features):
    seconds = model["intercept_s"] + sum(
        model["coefficients"][key] * features[key] for key in FEATURES
    )
    return max(0.0, seconds)


def train():
    raw = LABELS.read_text(encoding="utf-8")
    data = json.loads(raw)
    episodes = sorted(data["episodes"], key=lambda e: e["seed"])
    if data["source"] != "SUMO" or [e["seed"] for e in episodes] != list(range(101, 141)):
        raise ValueError("Expected the T71 SUMO seed partition")
    rows = []
    for episode in episodes:
        probe = episode["eta_probe"]
        onset = episode["green_s"]
        features = {
            **episode["history"][-1],
            "remaining_m": probe["remaining_m"],
            "speed_kmh": probe["speed_kmh"],
        }
        actual = probe["arrived_s"] - onset
        if actual <= 0 or probe["speed_kmh"] < 0:
            raise ValueError("Expected an inbound probe at green onset")
        rows.append((episode["seed"], onset, {k: features[k] for k in FEATURES}, actual))
    # Standardize from the training partition only, then export in the original units.
    x = [list(f.values()) for _, _, f, _ in rows[:24]]
    scaler = StandardScaler().fit(x)
    fit = Ridge(alpha=1.0).fit(scaler.transform(x), [r[-1] for r in rows[:24]])
    weights = fit.coef_ / scaler.scale_
    model = {
        "source": data["source"],
        "mode": "SIMULATION",
        "clock": data["clock"],
        "sumo_version": data["sumo_version"],
        "plan_id": data["plan_id"],
        "label_sha256": hashlib.sha256(raw.encode()).hexdigest(),
        "target": "seconds from green onset to probe leaving the inbound edge",
        "algorithm": "standardized ridge, alpha=1, clipped at zero",
        "train_seeds": [101, 124],
        "test_seeds": [125, 140],
        "coefficients": {k: round(float(w), 10) for k, w in zip(FEATURES, weights, strict=True)},
        "intercept_s": round(float(fit.intercept_ - weights @ scaler.mean_), 10),
    }
    test = [
        {
            "seed": seed,
            "as_of": stamp,
            "actual_s": actual,
            "prediction_s": round(predict(model, f), 6),
            "free_flow_s": round(f["remaining_m"] / 16.67, 6),
        }
        for seed, stamp, f, actual in rows[24:]
    ]

    def errors(key):
        residual = [row[key] - row["actual_s"] for row in test]
        return {
            "mae_s": round(sum(map(abs, residual)) / len(test), 6),
            "rmse_s": round(math.sqrt(sum(v * v for v in residual) / len(test)), 6),
        }

    return {
        **model,
        "simulation": {
            "n": len(test),
            "ridge": errors("prediction_s"),
            "free_flow": errors("free_flow_s"),
            "probes": test,
        },
        "real": {"status": "BLOCKED_EXTERNAL", "n": 0},
    }


def replay():
    start, end, now = "n_benthanh", "n_ltk_scene", 60.0
    samples = {"e_ntmk_1": EdgeTraffic(observed_at=59.0, simulated_kmh=5.0, storage_free=0.1)}
    scenario = {
        "start": start,
        "destination": end,
        "as_of": now,
        "traffic": {k: s.model_dump(exclude_unset=True) for k, s in samples.items()},
    }
    output = compare(HCMCRoadGraph(), start, end, samples, now)
    return {
        "mode": output["mode"],
        "source": output["source"],
        "clock": "simulation seconds",
        "input": scenario,
        "routes": {
            key: {
                k: round(v, 6) if isinstance(v, float) else v
                for k, v in output[key].items()
                if k != "steps"
            }
            for key in ("shortest", "free_flow", "traffic_aware", "alternative")
        },
    }


if __name__ == "__main__":
    for path, artifact in ((MODEL, train()), (REPLAY, replay())):
        path.write_text(json.dumps(artifact, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(path)
    print(json.loads(MODEL.read_text())["simulation"]["ridge"])
