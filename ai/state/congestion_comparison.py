"""T90: evaluate only reviewed observations, with a separate scripted stress test."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ai.calibration.camera_roi import load_profile
from ai.detection.camera_perception import TrafficObservation
from ai.state.camera_congestion import STATES, CameraCongestion
from data.scripts import validate_hcmc_pilot as pilot

SEED = 90
BASE = "hysteresis"
LAYOUTS = Path(__file__).resolve().parents[2] / "data/pilots/congestion_v2/layouts.json"


def stress_rows() -> list[dict]:
    """Exercise state changes on scripted lane layouts, never on field or detector data."""
    design = json.loads(LAYOUTS.read_bytes())
    profile = load_profile(design["roi_source"])
    if not profile or profile.roi_version != design["roi_version"]:
        raise ValueError("Missing stress fixture geometry")
    rows = []
    for session in design["sessions"]:
        split, name = session["split"], session["id"]
        rng = np.random.default_rng(session["seed"])
        camera = profile.model_copy(update={"camera_id": name})
        estimator = CameraCongestion()
        tick = 0
        for state in session["sequence"]:
            layout = design["layouts"][state][session["variant"]]
            vehicles = [c for c in layout if c != "."]
            for _ in range(design["steps"]):
                tick += 1
                visible = [c for c in vehicles if rng.random() >= session["drop_rate"]]
                pixels = sum(design["pixels"][c] for c in visible)
                proxy = min(1.0, pixels * rng.uniform(0.88, 1.12) / design["road_px"])
                obs = TrafficObservation(
                    source_id=name,
                    source_type="REPLAY",
                    mode=camera.mode,
                    captured_at=None,
                    ingested_at=None,
                    media_time_s=float(tick),
                    roi_version=camera.roi_version,
                    quality="USABLE",
                    counts={"car": len(visible)},
                    occupancy_proxy=proxy,
                    mean_confidence=0.8 if visible else None,
                )
                start = time.perf_counter_ns()
                estimate = estimator.estimate(obs, camera, "UNKNOWN")
                elapsed = (time.perf_counter_ns() - start) / 1e6
                rows.append(
                    {
                        "camera_id": name,
                        "session_id": name,
                        "roi_version": camera.roi_version,
                        "mode": design["mode"],
                        "split": split,
                        "time_s": float(tick),
                        "state": state,
                        "prediction": estimate.state,
                        "reason": estimate.reason,
                        "count": len(vehicles),
                        "predicted_count": estimate.count,
                        "occupancy": sum(design["pixels"][c] for c in vehicles) / design["road_px"],
                        "predicted_occupancy": estimate.occupancy_proxy,
                        "latency_ms": elapsed,
                        "confidence": estimate.confidence,
                        "queue": None,
                        "predicted_queue": None,
                        "clearance": None,
                    }
                )
    return rows


def features(row):
    # Same evidence gate for all candidates. Never impute a missed detection.
    if row["prediction"] not in STATES:
        return None
    return [row["predicted_count"], row["predicted_occupancy"]]


def predict(model, rows):
    results = []
    for row in rows:
        start = time.perf_counter_ns()
        x = features(row)
        prediction, confidence = "UNKNOWN", None
        if x is not None:
            probs = model.predict_proba([x])[0]
            prediction = str(model.classes_[np.argmax(probs)])
            confidence = float(max(probs))
        results.append(
            dict(
                row,
                prediction=prediction,
                probability=confidence,
                latency_ms=(time.perf_counter_ns() - start) / 1e6,
            )
        )
    return results


def metrics(rows):
    out = pilot.metrics(rows)
    positives = [r for r in rows if r["state"] == "CRITICAL"]
    negatives = [r for r in rows if r["state"] in STATES[:-1]]
    scored = [r for r in rows if r["state"] in STATES and r.get("probability") is not None]
    calibration_error = 0.0
    for index in range(10):
        group = [r for r in scored if min(9, int(r["probability"] * 10)) == index]
        if group:
            accuracy = mean(r["prediction"] == r["state"] for r in group)
            calibration_error += len(group) * abs(accuracy - mean(r["probability"] for r in group))
    out.update(
        critical_support=len(positives),
        critical_recall=mean(r["prediction"] == "CRITICAL" for r in positives)
        if positives
        else None,
        false_alerts=sum(r["prediction"] == "CRITICAL" for r in negatives) if negatives else None,
        false_alert_rate=mean(r["prediction"] == "CRITICAL" for r in negatives)
        if negatives
        else None,
        probability_samples=len(scored),
        top_label_ece=calibration_error / len(scored) if scored else None,
        p95_decision_ms=float(np.percentile([r["latency_ms"] for r in rows], 95)) if rows else None,
    )
    out["frames"] = out.pop("test_frames")
    return out


def rank(m):
    # On a tie, prefer a measured calibration error to an unavailable probability.
    return (
        -m["macro_f1_supported_states"],
        -m["critical_recall"],
        m["false_alert_rate"],
        m["top_label_ece"] if m["top_label_ece"] is not None else float("inf"),
        m["p95_decision_ms"],
    )


def compare(rows):
    if len({r["mode"] for r in rows}) > 1:
        raise ValueError("Never mix fixture and field data")
    groups = {s: [] for s in pilot.SPLITS}
    owners = {}
    for row in rows:
        split = row["split"]
        for key in ("camera_id", "session_id"):
            if owners.setdefault((key, row[key].casefold()), split) != split:
                raise ValueError("Camera or session leakage")
        groups[split].append(row)
    train = [r for r in groups["train"] if r["state"] in STATES and features(r) is not None]
    eligible = all(
        set(STATES) <= {r["state"] for r in cohort if features(r) is not None}
        for cohort in (train, groups["val"])
    )
    models = {}
    if eligible:
        x, y = [features(r) for r in train], [r["state"] for r in train]
        models = {
            "logistic": make_pipeline(StandardScaler(), LogisticRegression(random_state=SEED)),
            "random_forest": RandomForestClassifier(n_estimators=64, random_state=SEED, n_jobs=1),
        }
        for model in models.values():
            model.fit(x, y)

    def evaluate(split):
        cohort = groups[split]
        return {
            BASE: metrics(cohort),
            **{name: metrics(predict(model, cohort)) for name, model in models.items()},
        }

    validation = evaluate("val")
    winner = min(validation, key=lambda key: rank(validation[key])) if eligible else None
    return {
        "splits": {
            s: {
                "frames": len(group),
                "sessions": sorted(
                    {(r["camera_id"], r["roi_version"], r["session_id"]) for r in group}
                ),
                "support": {
                    state: sum(r["state"] == state for r in group) for state in (*STATES, "UNKNOWN")
                },
            }
            for s, group in groups.items()
        },
        "training_rows": len(train),
        "status": "COMPARED" if eligible else "INSUFFICIENT_TRAIN_OR_VALIDATION_LABELS",
        "validation": validation,
        "selected_on_validation": winner,
        "test": evaluate("test"),
    }


def evaluate_release(path=pilot.MANIFEST, grants=None):
    rows = []
    audit = pilot.run(path, evaluate=True, grants_path=grants, comparison_rows=rows)
    return {
        "manifest_sha256": audit["manifest_sha256"],
        "detector": audit["baseline"],
        "mode": rows[0]["mode"] if rows else None,
        "comparison": compare(rows),
        "test_observations": [
            {
                k: r[k]
                for k in (
                    "camera_id",
                    "session_id",
                    "roi_version",
                    "time_s",
                    "state",
                    "prediction",
                    "count",
                    "predicted_count",
                    "occupancy",
                    "predicted_occupancy",
                    "confidence",
                    "switch_margin",
                    "reason",
                )
            }
            for r in rows
            if r["split"] == "test"
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=pilot.MANIFEST)
    parser.add_argument("--grants", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.manifest.resolve() != pilot.MANIFEST and args.output.resolve().is_relative_to(
        pilot.ROOT
    ):
        parser.error("Keep private session reports outside Git")
    result = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "seed": SEED,
        "reviewed": evaluate_release(args.manifest, args.grants),
        "scripted": {
            "mode": "SYNTHETIC_STRESS",
            "design_sha256": pilot.text_digest(LAYOUTS),
            "comparison": compare(stress_rows()),
        },
    }
    args.output.write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf8", newline="\n"
    )


if __name__ == "__main__":
    main()
