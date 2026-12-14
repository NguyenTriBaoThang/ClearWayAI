"""T92 split conformal clearance on the held-out SUMO movement, never a signal command."""

from __future__ import annotations

import json
import math
from pathlib import Path

from ai.clearance import plan_models as pm

FOLDER = pm.OUTPUT / "uncertainty"
EPISODES = pm.DATA.with_name("uncertainty_episodes.json")
LEVELS = (80, 90, 95)
LINK = "408246393#5"


def quantile(scores, level):
    """Finite-sample conformal rank. None represents an unbounded score after censoring."""
    if level not in LEVELS:
        raise ValueError("Unsupported coverage")
    rank = math.ceil((len(scores) + 1) * level / 100)
    ordered = sorted(x for x in scores if x is not None)
    return ordered[rank - 1] if rank <= len(ordered) else None


def model_files(folder: Path):
    return {
        name: pm.digest(folder / name)
        for name in ("schema.json", "discharge.json", "registry.json")
    }


def load(folder=pm.OUTPUT):
    cal = folder / "uncertainty/calibration.json"
    if pm.digest(cal) != cal.with_suffix(".sha256").read_text(encoding="ascii").strip():
        raise ValueError("Calibration mismatch")
    data = json.loads(cal.read_bytes())
    schema = json.loads((folder / "schema.json").read_bytes())
    if (
        data["version"] != 1
        or data["movement"] != LINK
        or set(data["ranges"]) != set(pm.OBS)
        or data["model_files"] != model_files(folder)
        or tuple(schema["order"]) != pm.FEATURES
        or tuple(schema["clock_s"]) != pm.HISTORY
        or schema["thresholds"] != pm.LIMITS
        or schema["decision_s"] != pm.DECISION
        or schema["horizon_s"] != pm.HORIZON
    ):
        raise ValueError("Model or schema mismatch")
    data["coefficients"] = json.loads((folder / "discharge.json").read_bytes())["coefficients"]
    return data


def check_history(history, now, ranges):
    if not history or len(history) != len(pm.HISTORY):
        return "MISSING_HISTORY"
    for row in history:
        if any(row.get(k) is None for k in (*pm.OBS, "t")):
            return "MISSING_FEATURE"
        if set(row) != {*pm.OBS, "t"}:
            return "SCHEMA_MISMATCH"
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in row.values()):
            return "INVALID_FEATURE"
        if any(
            not float(row[k]).is_integer()
            for k in ("vehicles", "motorcycles", "upstream_count", "stopped")
        ):
            return "INVALID_COUNT"
        if any(not lo <= row[k] <= hi for k, (lo, hi) in ranges.items()):
            return "OUT_OF_DOMAIN"
    if not 0 <= now - history[-1]["t"] <= pm.STEP:
        return "STALE_OR_FUTURE"
    if now != pm.DECISION or tuple(r["t"] for r in history) != pm.HISTORY:
        return "CLOCK_MISMATCH"
    return None


def point(history, plan, coefficients):
    x = pm.encode(history, plan)
    terms = pm.discharge_terms(x)
    effects = [float(a * b) for a, b in zip(terms, coefficients, strict=True)]
    explanation = dict(
        zip(("startup_s", "car_service_s", "motorcycle_service_s"), effects, strict=True)
    )
    explanation["phase_delay_s"] = float(x[-1, 8])
    return sum(explanation.values()), explanation


def interval(history, plan, now, link, level, *, bundle=None):
    result = {
        "status": "UNKNOWN",
        "reason": "CALIBRATION_UNAVAILABLE",
        "model": None,
        "lower_s": None,
        "upper_s": None,
        "point_s": None,
        "confidence": None,
        "explanation": None,
    }
    if link != LINK:
        return result | {"reason": "UNSUPPORTED_MOVEMENT"}
    if level not in LEVELS:
        return result | {"reason": "UNSUPPORTED_COVERAGE"}
    try:
        data = load() if bundle is None else bundle
        issue = check_history(history, now, data["ranges"])
        if issue:
            return result | {"reason": issue}
        if plan["drain_green_s"][0] is None:
            return result | {"reason": "MISSING_PHASE"}
        entry = data["plans"].get(f"{plan['gate_hold_s']}/{plan['drain_extra_s']}")
        if not entry:
            return result | {"reason": "UNSUPPORTED_PLAN"}
        if entry["blocked"]:
            return result | {"reason": "CENSORED_PLAN"}
        radius = entry["radii_s"][str(level)]
        if radius is None:
            return result | {"reason": "NO_FINITE_BOUND"}
        try:
            prediction, terms = point(history, plan, data["coefficients"])
        except ValueError:
            return result | {"reason": "INVALID_PLAN_OR_FEATURE"}
        upper = prediction + radius
        if not (0 <= prediction <= upper <= pm.HORIZON):
            return result | {"reason": "OUTSIDE_HORIZON"}
        return {
            "status": "BOUNDED",
            "reason": "PLAN_CONFORMAL",
            "model": "T91_DISCHARGE",
            "lower_s": max(0, prediction - radius),
            "point_s": prediction,
            "upper_s": upper,
            "confidence": {
                "kind": "MARGINAL_COVERAGE_TARGET",
                "level": level / 100,
                "calibration_seeds": entry["samples"],
            },
            "explanation": {
                **terms,
                "radius_s": radius,
                "initial_count": history[-1]["vehicles"],
                "motorcycles": history[-1]["motorcycles"],
            },
        }
    except (ValueError, TypeError, KeyError, OSError, IndexError, OverflowError):
        return result
