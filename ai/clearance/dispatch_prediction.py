"""Phase-conditional clearance for a read-only dispatch forecast."""

from __future__ import annotations

import hashlib
import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Annotated

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from ai.clearance.features import CATEGORICAL_FEATURES, NUMERICAL_FEATURES
from ai.clearance.model_registry import ClearanceModelRegistry, UnifiedClearancePredictor
from ai.clearance.sequence_models import SequencePredictor
from ai.clearance.tabular_models import ClearancePredictor

ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = ROOT / "models/clearance"
CALIBRATION = MODEL_DIR / "dispatch_residuals.json"
PLAN = "NODE_A_EB_THROUGH_90S"
QUEUE = "queue_allowance"
TABULAR = "gradient_boosting"
SEQUENCE = "clearance_gru"
FEATURES = [*NUMERICAL_FEATURES, *CATEGORICAL_FEATURES]
Ratio = Annotated[float, Field(ge=0, le=1)]
Seconds = Annotated[float, Field(ge=0)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class TrafficSample(Record):
    timestamp: float
    queue_length_m: Seconds | None = None
    queued_vehicle_count: Annotated[int, Field(ge=0, strict=True)] | None = None
    motorcycle_ratio: Ratio | None = None
    heavy_vehicle_count: Annotated[int, Field(ge=0, strict=True)] | None = None
    approach_occupancy: Ratio | None = None
    downstream_occupancy: Ratio | None = None
    hour_of_day: Annotated[int, Field(ge=0, le=23)] | None = None
    scenario_id: str | None = None
    node_id: str | None = None
    approach_id: str | None = None
    weather: str | None = None


@lru_cache(maxsize=1)
def registry() -> ClearanceModelRegistry:
    return ClearanceModelRegistry(MODEL_DIR)


def model_pins() -> dict:
    entries = json.loads((MODEL_DIR / "model_registry_manifest.json").read_bytes())["models"]
    return {name: entries[name]["sha256"] for name in (TABULAR, SEQUENCE)} | {
        "sequence_pipeline": "4f5215e03961c05acd143673c1edb78ada4863486d17360808e0dbb22b4321c5"
    }


@lru_cache(maxsize=2)
def checked_model(name: str, digest: str, pipeline_digest: str):
    reg = registry()
    meta = reg.get_model_metadata(name)
    if (
        not meta
        or meta.sha256 != digest
        or hashlib.sha256((MODEL_DIR / meta.filename).read_bytes()).hexdigest() != digest
    ):
        raise ValueError("MODEL_DIGEST_MISMATCH")
    model: SequencePredictor | ClearancePredictor
    if name == SEQUENCE:
        if (
            hashlib.sha256((MODEL_DIR / "sequence_pipeline.joblib").read_bytes()).hexdigest()
            != pipeline_digest
        ):
            raise ValueError("PIPELINE_DIGEST_MISMATCH")
        model = reg.load_sequence_model(name)
    else:
        model = reg.load_tabular_model(name)
    pipeline = model.pipeline
    expected = NUMERICAL_FEATURES + [
        f"{col}_{v}" for col in CATEGORICAL_FEATURES for v in pipeline.cat_categories[col]
    ]
    if (
        not pipeline.is_fitted
        or pipeline.feature_names != expected
        or set(pipeline.num_means) != set(NUMERICAL_FEATURES)
    ):
        raise ValueError("MODEL_SCHEMA_MISMATCH")
    return model


def point(name: str, rows: list[dict], pins: dict) -> float:
    if name == QUEUE:
        return 2.0 + rows[-1]["queue_length_m"] / 2.5
    model = checked_model(name, pins[name], pins["sequence_pipeline"])
    for row in rows:
        if any(row[col] not in model.pipeline.cat_categories[col] for col in CATEGORICAL_FEATURES):
            raise ValueError("UNSEEN_CATEGORY")
    result = (
        model.predict_sequence(pd.DataFrame(rows))
        if name == SEQUENCE
        else model.predict_features_dict(rows[-1])
    )
    if not math.isfinite(result) or result < 0:
        raise ValueError("INVALID_PREDICTION")
    return result


def unavailable(reason: str) -> dict:
    return {
        "model": None,
        "reason": reason,
        "point_s": None,
        "upper_s": None,
        "planning_allowance_s": UnifiedClearancePredictor.DEFAULT_SAFE_CLEARANCE_SEC,
        "missing_features": [],
        "bound_source": None,
    }


@lru_cache(maxsize=1)
def calibration() -> dict:
    return json.loads(CALIBRATION.read_bytes())


def clearance(
    samples: list[TrafficSample], source: str, edge: str | None, plan: str, now: float
) -> dict:
    if not samples:
        return unavailable("NO_TRAFFIC_EVIDENCE")
    latest = samples[-1]
    if not 0 <= now - latest.timestamp <= 10:
        return unavailable("STALE_TRAFFIC")
    if source != "SUMO" or edge != "edge_west_to_a" or plan != PLAN:
        return unavailable("OUTSIDE_CALIBRATED_PLAN_OR_DOMAIN")
    try:
        cal = calibration()
        if cal["source"] != source or cal["plan_id"] != plan or cal["feature_schema"] != FEATURES:
            return unavailable("CALIBRATION_MISMATCH")
        limits = cal["domain"]
        for key in FEATURES:
            values = limits[key]
            if not isinstance(values, list) or not values:
                return unavailable("CALIBRATION_MISMATCH")
            if key in NUMERICAL_FEATURES and (
                len(values) != 2
                or not all(isinstance(v, (float, int)) for v in values)
                or not values[0] <= values[1]
            ):
                return unavailable("CALIBRATION_MISMATCH")
        pins = cal["model_sha256"]
    except (OSError, KeyError, ValueError, TypeError):
        return unavailable("CALIBRATION_UNAVAILABLE")
    rows = [s.model_dump(exclude={"timestamp"}) for s in samples]

    def in_domain(row):
        return all(
            v is None
            or (limits[k][0] <= v <= limits[k][1] if k in NUMERICAL_FEATURES else v in limits[k])
            for k, v in row.items()
        )

    missing = [k for k in FEATURES if rows[-1][k] is None]
    if not in_domain(rows[-1]):
        return unavailable("DOMAIN_SHIFT") | {"missing_features": missing}
    if latest.queue_length_m is None:
        return unavailable("QUEUE_UNKNOWN") | {"missing_features": missing}
    candidates = []
    if not missing:
        if (
            len(samples) == 5
            and all(
                abs(b.timestamp - a.timestamp - 1) < 0.05
                for a, b in zip(samples, samples[1:], strict=False)
            )
            and all(None not in r.values() and in_domain(r) for r in rows)
        ):
            candidates.append(SEQUENCE)
        candidates.append(TABULAR)
    candidates.append(QUEUE)
    reason = "MISSING_FEATURES" if missing else "CALIBRATED"
    for name in candidates:
        try:
            if name != QUEUE and (
                pins[name] != model_pins()[name]
                or (
                    name == SEQUENCE
                    and pins["sequence_pipeline"] != model_pins()["sequence_pipeline"]
                )
            ):
                raise ValueError("PIN_MISMATCH")
            prediction = point(name, rows if name == SEQUENCE else rows[-1:], pins)
            upper = prediction + cal["models"][name]["residual_s"]
            if not math.isfinite(upper) or upper < prediction or upper > 90:
                return unavailable("NO_BOUND_WITHIN_GREEN")
            return {
                "model": name,
                "reason": reason,
                "point_s": prediction,
                "upper_s": upper,
                "missing_features": missing,
                "planning_allowance_s": upper,
                "bound_source": "SUMO_ONE_SIDED_RESIDUAL",
                "target_coverage": cal["target_coverage"],
            }
        except (
            ImportError,
            OSError,
            KeyError,
            TypeError,
            ValueError,
            RuntimeError,
            AttributeError,
        ):
            reason = "MODEL_OR_SCHEMA_MISMATCH"
    return unavailable(reason)
