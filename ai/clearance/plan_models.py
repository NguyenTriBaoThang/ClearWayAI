"""Offline action-conditioned regressors for the T91 SUMO endpoint only."""

from __future__ import annotations

import argparse
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict

import numpy as np

from ai.clearance.sequence_models import ClearanceGRU
from simulation.experiments.hcmc_corridor import SOURCE, digest
from simulation.experiments.plan_clearance import (
    ACTIONS,
    DATA,
    DECISION,
    HISTORY,
    HORIZON,
    LIMITS,
    SPLITS,
    STEP,
    ready,
)

OUTPUT = Path(__file__).resolve().parents[2] / "models/clearance/plan_v2"
SEED = 91
OBS = ("upstream_count", "vehicles", "stopped", "storage", "downstream_storage", "motorcycles")
FEATURES = (*OBS, "gate_hold_s", "gate_green_duration_s", "drain_delay_s", "drain_green_duration_s")
XGB = {
    "n_estimators": 80,
    "learning_rate": 0.06,
    "max_depth": 3,
    "n_jobs": 1,
    "random_state": SEED,
    "tree_method": "hist",
    "objective": "reg:squarederror",
}


class GruConfig(TypedDict):
    hidden_dim: int
    learning_rate: float
    seed: int


class TrainingConfig(TypedDict):
    epochs: int
    batch_size: int


GRU: GruConfig = {"hidden_dim": 16, "learning_rate": 0.005, "seed": SEED}
FIT: TrainingConfig = {"epochs": 65, "batch_size": 16}
FILES = ("gru.npz", "xgboost.ubj", "scaler.json", "schema.json", "discharge.json")


def write(path, value):
    path.write_text(
        json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf8", newline="\n"
    )


def encode(history, plan):
    """Use five past observations and the known signal schedule, with no outcome fields."""
    if tuple(r["t"] for r in history) != HISTORY:
        raise ValueError("Require five ordered pre-decision samples")
    gate, extra = plan["gate_hold_s"], plan["drain_extra_s"]
    start, duration = plan["drain_green_s"]
    if (
        (gate, extra) not in ACTIONS
        or plan["gate_green_s"] != [DECISION + gate, 36]
        or start - DECISION not in (0, 4, 8)
        or duration != 16 + extra
    ):
        raise ValueError("Unregistered plan")
    rows = []
    for r in history:
        if not (
            0 <= r["stopped"] <= r["vehicles"]
            and 0 <= r["motorcycles"] <= r["vehicles"]
            and r["upstream_count"] >= 0
            and 0 <= r["storage"] <= 1
            and 0 <= r["downstream_storage"] <= 1
        ):
            raise ValueError("Invalid traffic history")
        rows.append(
            [*(r[k] for k in OBS), gate, plan["gate_green_s"][1], start - DECISION, duration]
        )
    values = np.array(rows, dtype=np.float32)
    if not np.isfinite(values).all():
        raise ValueError("Nonfinite inputs")
    return values


def split_rows(data):
    if (
        data["source"] != "T79_DBP_SUMO"
        or data["mode"] != "SIMULATION"
        or data["version"] != 1
        or data["thresholds"] != LIMITS
        or data["step_s"] != STEP
        or data["decision_s"] != DECISION
        or data["horizon_s"] != HORIZON
    ):
        raise ValueError("Unexpected SUMO contract")
    groups: dict[str, list[tuple[int, np.ndarray, float | None]]] = {key: [] for key in SPLITS}
    owners: dict[tuple[str, str | int], str] = {}
    spec = json.loads((SOURCE / "manifest.json").read_bytes())
    nodes = list(spec["signals"])
    for s in data["scenarios"]:
        split = s["split"]
        for key in ("scenario", "seed", "demand_sha256", "drain_node"):
            tag = (key, s[key])
            if tag in owners and (key != "drain_node" or owners[tag] != split):
                raise ValueError("Duplicate or leaked scenario, seed, demand or movement")
            owners[tag] = split
        if split not in SPLITS or s["seed"] not in SPLITS[split]:
            raise ValueError("Seed outside frozen split")
        position = list(SPLITS).index(split)
        gate, drain = nodes[position : position + 2]
        first = spec["map"]["route_nodes"].index(gate)
        links = [f"{spec['map']['main_way']}#{i}" for i in range(first - 1, first + 2)]
        if (s["gate_node"], s["drain_node"], s["links"]) != (gate, drain, links):
            raise ValueError("Unexpected gate, drain or link topology")
        if sorted((p["gate_hold_s"], p["drain_extra_s"]) for p in s["plans"]) != list(ACTIONS):
            raise ValueError("Incomplete paired actions")
        for p in s["plans"]:
            x = encode(s["history"], p)
            if p["drain_green_s"][0] != DECISION + s["demand"]["drain_delay_s"]:
                raise ValueError("Inconsistent phase timing")
            y = p["outcome"]
            target = y["clearance_s"]
            if y["status"] == "CENSORED":
                if (
                    target is not None
                    or y["observed_s"] != HORIZON
                    or y["streak"] >= LIMITS["consecutive"]
                ):
                    raise ValueError("Invalid censored label")
            elif (
                y["status"] != "CLEARED"
                or target is None
                or not 0 < target <= HORIZON
                or target != y["observed_s"]
                or y["streak"] != LIMITS["consecutive"]
                or not ready(y["remaining"], y)
            ):
                raise ValueError("Invalid clearance event")
            groups[split].append((s["seed"], x, target))
    if any(len(groups[key]) != len(seeds) * len(ACTIONS) for key, seeds in SPLITS.items()):
        raise ValueError("Incomplete split")
    return groups


def discharge_terms(x):
    """Constant startup and per-lane headways for the initial mixed fleet."""
    vehicles, motorcycles = float(x[-1, 1]), float(x[-1, 5])
    load = max(0, vehicles - LIMITS["max_queue"]) / 3
    share = motorcycles / max(vehicles, 1)
    return [1.0, load * (1 - share), load * share]


def normalize(x, scaler):
    return (x - np.asarray(scaler["mean"], dtype=np.float32)) / np.asarray(
        scaler["scale"], dtype=np.float32
    )


def fit(rows, folder):
    from scipy.optimize import nnls
    from xgboost import XGBRegressor

    complete = [(x, y) for _, x, y in rows if y is not None]
    if not complete:
        raise ValueError("No completed SUMO labels")
    x = np.stack([v[0] for v in complete])
    y = np.array([v[1] for v in complete], dtype=np.float32)
    coefficients, _ = nnls(np.array([discharge_terms(v) for v in x]), y - x[:, -1, 8])
    write(
        folder / "discharge.json",
        {
            "terms": ["startup_s", "car_headway_s", "motorcycle_headway_s"],
            "coefficients": coefficients.tolist(),
        },
    )
    scale = x.std(axis=(0, 1))
    scaler = {
        "mean": x.mean(axis=(0, 1)).tolist(),
        "scale": np.where(scale > 1e-6, scale, 1).tolist(),
    }
    write(folder / "scaler.json", scaler)
    write(
        folder / "schema.json",
        {
            "order": FEATURES,
            "clock_s": HISTORY,
            "decision_s": DECISION,
            "horizon_s": HORIZON,
            "step_s": STEP,
            "thresholds": LIMITS,
            "units": [
                "count",
                "count",
                "count",
                "fraction",
                "fraction",
                "count",
                "s",
                "s",
                "s",
                "s",
            ],
            "target": "clearance_s_given_observed_event",
            "xgboost_input": "last_scaled_row",
            "gru_input": "five_scaled_rows",
        },
    )
    z = normalize(x, scaler)
    tree = XGBRegressor(**XGB).fit(z[:, -1, :], y)
    tree.save_model(folder / "xgboost.ubj")
    gru = ClearanceGRU(input_dim=len(FEATURES), **GRU).fit(z, y, **FIT)
    gru.save(folder / "gru.npz")
    return tree, gru, scaler, coefficients


def load_bundle(folder=OUTPUT):
    registry = json.loads((folder / "registry.json").read_bytes())
    if registry["artifacts"] != {name: digest(folder / name) for name in FILES}:
        raise ValueError("Plan artifact checksum mismatch")
    schema = json.loads((folder / "schema.json").read_bytes())
    if (
        tuple(schema["order"]) != FEATURES
        or tuple(schema["clock_s"]) != HISTORY
        or schema["thresholds"] != LIMITS
        or schema["horizon_s"] != HORIZON
    ):
        raise ValueError("Incompatible plan feature schema")
    from xgboost import XGBRegressor

    tree = XGBRegressor(n_jobs=1)
    tree.load_model(folder / "xgboost.ubj")
    return (
        tree,
        ClearanceGRU.load(folder / "gru.npz"),
        json.loads((folder / "scaler.json").read_bytes()),
        np.array(json.loads((folder / "discharge.json").read_bytes())["coefficients"]),
    )


def predictors(bundle):
    tree, gru, scaler, coefficients = bundle
    return {
        "discharge": lambda x: float(x[-1, 8] + np.dot(discharge_terms(x), coefficients)),
        "xgboost": lambda x: float(tree.predict(normalize(x[-1:], scaler))[0]),
        "gru": lambda x: float(gru.predict(normalize(x, scaler))[0]),
    }


def evaluate(rows, bundle):
    reports = {}
    for name, fn in predictors(bundle).items():
        fn(rows[0][1])
        latencies = []
        residuals = []
        for seed, x, y in rows:
            start = time.perf_counter_ns()
            pred = fn(x)
            latencies.append((time.perf_counter_ns() - start) / 1e6)
            residuals.append(
                {
                    "seed": seed,
                    "gate_hold_s": int(x[-1, 6]),
                    "drain_green_s": int(x[-1, 9]),
                    "observed_s": y,
                    "prediction_s": pred,
                    "residual_s": y - pred if y is not None else None,
                }
            )
        err = [r["residual_s"] for r in residuals if r["residual_s"] is not None]
        reports[name] = {
            "mae_s": float(np.mean(np.abs(err))) if err else None,
            "rmse_s": math.sqrt(float(np.mean(np.square(err)))) if err else None,
            "p50_ms": float(np.median(latencies)),
            "p95_ms": float(np.percentile(latencies, 95)),
            "residuals": residuals,
        }
    return reports


def train(dataset=DATA, folder=OUTPUT):
    import xgboost

    data = json.loads(dataset.read_bytes())
    groups = split_rows(data)
    folder.mkdir(parents=True, exist_ok=True)
    original = fit(groups["train"], folder)
    registry = {
        "id": "T91_SUMO_PLAN_V1",
        "scope": "OFFLINE_ONLY",
        "source": data["source"],
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_sha256": digest(dataset),
        "seed": SEED,
        "numpy": np.__version__,
        "xgboost_version": xgboost.__version__,
        "config": {"xgboost": XGB, "gru": {**GRU, **FIT}},
        "artifacts": {name: digest(folder / name) for name in FILES},
        "splits": {
            key: {
                "episodes": len(rows),
                "censored": sum(y is None for _, _, y in rows),
                "seeds": sorted({s for s, _, _ in rows}),
            }
            for key, rows in groups.items()
        },
    }
    write(folder / "registry.json", registry)
    loaded = load_bundle(folder)
    example = groups["train"][0][1]
    for name, fn in predictors(original).items():
        np.testing.assert_allclose(fn(example), predictors(loaded)[name](example), rtol=1e-6)
    validation = evaluate(groups["val"], loaded)
    selected = min(
        (name for name, score in validation.items() if score["mae_s"] is not None),
        key=lambda name: validation[name]["mae_s"],
        default=None,
    )
    report = {
        "dataset_sha256": registry["dataset_sha256"],
        "mode": "SUMO_COMPLETE_CASE_ONLY",
        "selected_on_val_mae": selected,
        "val": validation,
        "test": evaluate(groups["test"], loaded),
    }
    write(folder / "evaluation.json", report)
    registry.update(
        selected_on_val_mae=selected, evaluation_sha256=digest(folder / "evaluation.json")
    )
    write(folder / "registry.json", registry)
    return registry


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DATA)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    print(json.dumps(train(args.dataset, args.output), indent=2))
