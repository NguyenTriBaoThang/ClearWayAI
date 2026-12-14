"""Build the T92 independent calibration and evaluation cohorts with the T91 generator."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from statistics import mean

from ai.clearance import plan_models as pm
from ai.clearance.uncertainty import (
    EPISODES,
    FOLDER,
    LEVELS,
    LINK,
    check_history,
    interval,
    model_files,
    point,
    quantile,
)
from simulation.experiments.plan_clearance import collect

CAL = range(92001, 92031)
TEST = range(92031, 92051)


def generate():
    # The T91 collector selects the downstream topology by the original split key.
    data = collect(splits={"test": range(CAL.start, TEST.stop)})
    for row in data["scenarios"]:
        row["split"] = "calibration" if row["seed"] in CAL else "evaluation"
    pm.write(EPISODES, data)


def checked(old, new):
    for k in (
        "mode",
        "source",
        "horizon_s",
        "thresholds",
        "step_s",
        "decision_s",
        "gateway",
        "sumo",
    ):
        if old[k] != new[k]:
            raise ValueError("SUMO contract changed")
    seen = {k: {r[k] for r in old["scenarios"]} for k in ("seed", "demand_sha256", "scenario")}
    expected = next(r for r in old["scenarios"] if r["split"] == "test")
    for s in new["scenarios"]:
        for k, values in seen.items():
            if s[k] in values:
                raise ValueError("Scenario leakage")
            values.add(s[k])
        if any(s[k] != expected[k] for k in ("gate_node", "drain_node", "links")):
            raise ValueError("Unexpected movement")
        if sorted((p["gate_hold_s"], p["drain_extra_s"]) for p in s["plans"]) != list(pm.ACTIONS):
            raise ValueError("Incomplete action set")
        for p in s["plans"]:
            y = p["outcome"]
            if y["status"] == "CENSORED":
                if y["clearance_s"] is not None or y["observed_s"] != pm.HORIZON:
                    raise ValueError("Invalid censoring")
            elif (
                y["status"] != "CLEARED"
                or y["clearance_s"] != y["observed_s"]
                or not 0 < y["clearance_s"] <= pm.HORIZON
                or not pm.ready(y["remaining"], y)
            ):
                raise ValueError("Invalid target")
    for split, seeds in (("calibration", CAL), ("evaluation", TEST)):
        if {r["seed"] for r in new["scenarios"] if r["split"] == split} != set(seeds):
            raise ValueError("Wrong seed split")
    if len(new["scenarios"]) != len(CAL) + len(TEST):
        raise ValueError("Extra scenarios")


def key(plan):
    return f"{plan['gate_hold_s']}/{plan['drain_extra_s']}"


def calibrate(old, new):
    pm.split_rows(old)
    checked(old, new)
    registry = json.loads((pm.OUTPUT / "registry.json").read_bytes())
    report = pm.OUTPUT / "evaluation.json"
    if (
        registry["dataset_sha256"] != pm.digest(pm.DATA)
        or registry["evaluation_sha256"] != pm.digest(report)
        or any(
            pm.digest(pm.OUTPUT / k) != registry["artifacts"][k]
            for k in ("schema.json", "discharge.json")
        )
    ):
        raise ValueError("T91 artifact mismatch")
    maes = {name: row["mae_s"] for name, row in json.loads(report.read_bytes())["val"].items()}
    if (
        min(maes, key=lambda name: maes[name]) != "discharge"
        or registry["selected_on_val_mae"] != "discharge"
    ):
        raise ValueError("Model selection changed")
    coeff = json.loads((pm.OUTPUT / "discharge.json").read_bytes())["coefficients"]
    train = [r for s in old["scenarios"] if s["split"] == "train" for r in s["history"]]
    ranges = {k: [min(r[k] for r in train), max(r[k] for r in train)] for k in pm.OBS}
    blocked = {
        key(p)
        for s in old["scenarios"]
        if s["split"] in ("train", "val")
        for p in s["plans"]
        if p["outcome"]["status"] == "CENSORED"
    }
    scores: dict[str, list[float | None]] = {f"{gate}/{extra}": [] for gate, extra in pm.ACTIONS}
    seeds = []
    for s in new["scenarios"]:
        if s["split"] != "calibration" or check_history(s["history"], pm.DECISION, ranges):
            continue
        seeds.append(s["seed"])
        for p in s["plans"]:
            pred, _ = point(s["history"], p, coeff)
            y = p["outcome"]["clearance_s"]
            scores[key(p)].append(None if y is None else abs(y - pred))
    plans = {
        k: {
            "blocked": k in blocked,
            "samples": len(v),
            "censored": v.count(None),
            "radii_s": {str(level): quantile(v, level) for level in LEVELS},
        }
        for k, v in scores.items()
    }
    return {
        "version": 1,
        "movement": LINK,
        "validation_mae_s": maes,
        "model_files": model_files(pm.OUTPUT),
        "ranges": ranges,
        "calibration_seeds": seeds,
        "plans": plans,
    }


def metrics(rows):
    issued = [r for r in rows if r["upper_s"] is not None]
    complete = [r for r in issued if r["actual_s"] is not None]

    def avg(values):
        return mean(values) if values else None

    return {
        "episodes": len(rows),
        "issued": len(issued),
        "censored": sum(r["actual_s"] is None for r in rows),
        "coverage": avg(
            [
                r["actual_s"] is not None and r["lower_s"] <= r["actual_s"] <= r["upper_s"]
                for r in issued
            ]
        ),
        "width_s": avg([r["upper_s"] - r["lower_s"] for r in issued]),
        "point_under_rate": avg(
            [r["actual_s"] is None or r["actual_s"] > r["point_s"] for r in issued]
        ),
        "upper_miss_rate": avg(
            [r["actual_s"] is None or r["actual_s"] > r["upper_s"] for r in issued]
        ),
        "mae_s": avg([abs(r["actual_s"] - r["point_s"]) for r in complete]),
        "abstentions": dict(Counter(r["reason"] for r in rows if r["upper_s"] is None)),
    }


def evaluate(data, level):
    rows = []
    for s in data["scenarios"]:
        if s["split"] != "evaluation":
            continue
        last = s["history"][-1]
        for p in s["plans"]:
            y = interval(s["history"], p, pm.DECISION, s["links"][1], level)
            rows.append(
                {
                    "seed": s["seed"],
                    "plan": key(p),
                    "load": "lower" if last["vehicles"] <= 18 else "higher",
                    "motorcycle_share": "below_half"
                    if last["motorcycles"] * 2 < last["vehicles"]
                    else "half_or_more",
                    "actual_s": p["outcome"]["clearance_s"],
                    **{k: y[k] for k in ("lower_s", "point_s", "upper_s", "reason")},
                }
            )
    result = {"overall": metrics(rows)}
    for k in ("load", "motorcycle_share", "plan"):
        result[k] = {
            v: metrics([r for r in rows if r[k] == v]) for v in sorted({r[k] for r in rows})
        }
    return result


def run():
    old = json.loads(pm.DATA.read_bytes())
    new = json.loads(EPISODES.read_bytes())
    calibration = calibrate(old, new)
    FOLDER.mkdir(exist_ok=True)
    path = FOLDER / "calibration.json"
    pm.write(path, calibration)
    path.with_suffix(".sha256").write_text(pm.digest(path) + "\n", encoding="ascii", newline="\n")
    report = {
        "source": new["source"],
        "mode": new["mode"],
        "generated_utc": new["generated_utc"],
        "episodes_sha256": pm.digest(EPISODES),
        "calibration_sha256": pm.digest(path),
        "evaluation_seeds": list(TEST),
        "by_target": {str(level): evaluate(new, level) for level in LEVELS},
    }
    pm.write(FOLDER / "evaluation.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generate", action="store_true")
    if parser.parse_args().generate:
        generate()
    print(run()["by_target"]["90"]["overall"])
