"""T105. Publish complete denominators and paired estimates from the raw SUMO attempts."""

import json
import math
from collections import Counter
from itertools import product
from statistics import mean, stdev

from simulation.experiments import benchmark_report as prior
from simulation.experiments.final_benchmark import (
    COMPLIANCE,
    CORE,
    END,
    MIX,
    MODEL,
    POLICIES,
    ROOT,
    SCENARIOS,
    base,
)

METRICS = (*prior.METRICS, "side_p95_wait_s", "ready_claims", "false_ready_count", "worst_scene_s")
COMPARISONS = [(p, "B0") for p in POLICIES[1:]] + [(f"B{i}", f"B{i - 1}") for i in range(3, 7)]
INPUTS = (
    "demand_sha256",
    "network_sha256",
    "warmup_s",
    "end_s",
    "step_s",
    "distance_m",
    "vehicles",
    "stock",
    "cross",
    "motorcycles",
    "compliance_pct",
    "diverted",
)
DECISIONS = ("decision_s", "requested", "gate_s", "drain_s", "veto", "review")
FIELD = ROOT / "data/pilots/hcmc_v2/manifest.json"


def validate(manifest, rows):
    if (
        manifest["mode"] != "ISOLATED_SUMO"
        or tuple(manifest["policies"]) != POLICIES
        or tuple(manifest["scenarios"]) != SCENARIOS
        or manifest["horizon_s"] != END
        or manifest["ppo_sha256"] != base.digest(MODEL.read_bytes())
        or not manifest["seeds"]
    ):
        raise ValueError("Unexpected final benchmark specification")
    index = prior.audit(manifest, rows)
    for key, row in index.items():
        if row["status"] != "OK":
            continue
        case, seed, policy = key
        info, raw, metrics = row["input"], row["raw"], row["metrics"]
        decision = row["decision"]
        if (
            decision["gate_s"] not in (0, 6)
            or decision["drain_s"] not in (0, 6)
            or (policy == "B0" and (decision["gate_s"] or decision["drain_s"]))
            or (
                policy == "B6"
                and (decision["gate_s"] or not decision["mask"][int(decision["drain_s"] / 6)])
            )
        ):
            raise ValueError(f"Invalid treatment for {key}")
        source = index[case, seed, row["realization"]]
        if source["status"] != "OK":
            row.update(status="UNMATCHED", error="Missing source realization")
            continue
        if (
            any(k not in info for k in INPUTS)
            or info["warmup_s"] != base.DISPATCH
            or info["end_s"] != END
            or info["step_s"] != base.STEP
            or info["vehicles"] != raw["finished"]
            or set(info["evs"]) != set(raw["evs"])
            or len(info["evs"]) != (2 if case == "two_ev" else 1)
            or any(
                ev["dispatch"] != info["warmup_s"]
                or len(ev["path"]) != (2 if case == "route_change" else 1)
                for ev in raw["evs"].values()
            )
            or info["compliance_pct"] != COMPLIANCE.get(case)
            or info["diverted"] != COMPLIANCE.get(case, 0) // 25
            or info["motorcycles"] * 100 != MIX.get(case, 0) * (info["vehicles"] - len(info["evs"]))
            or any(metrics[k] is not None and not math.isfinite(metrics[k]) for k in METRICS)
            or (metrics["false_ready_rate"] is None) != (metrics["ready_claims"] == 0)
            or metrics["ready_claims"] != raw["ready_claims"]
            or metrics["false_ready_count"]
            != sum(c["false"] for ev in raw["evs"].values() for c in ev["claims"])
            or metrics["safety_violations"] != len(raw["collisions"])
        ):
            raise ValueError(f"Invalid input or measurement for {key}")
        if (
            any(source["decision"][k] != row["decision"][k] for k in ("gate_s", "drain_s"))
            or any(source["metrics"][k] != metrics[k] for k in METRICS if k != "compute_ms")
            or raw != source["raw"]
        ):
            raise ValueError(f"Inconsistent replay for {key}")
    return index


def paired(samples):
    # One equally weighted value per seed, even when the same seed drives multiple scenes.
    deltas = []
    n = failed = unknown = 0
    for pairs in samples:
        block = []
        for a, b, metric in pairs:
            if a["status"] != "OK" or b["status"] != "OK":
                failed += 1
                continue
            x, y = a["metrics"][metric], b["metrics"][metric]
            if x is None or y is None:
                unknown += 1
                continue
            block.append(x - y)
            n += 1
        if block:
            deltas.append(mean(block))
    center, lo, hi = prior.interval(deltas)
    sd = stdev(deltas) if len(deltas) > 1 else None
    return {
        "n_pairs": n,
        "failed_or_unmatched": failed,
        "unavailable": unknown,
        "n_seeds": len(deltas),
        "mean_delta": center,
        "ci95_low": lo,
        "ci95_high": hi,
        "cohen_dz": center / sd if sd and sd > 1e-12 else None,
    }


def tables(index, seeds):
    summary = []
    comparisons = []
    for group in (*SCENARIOS, "CORE"):
        cases = CORE if group == "CORE" else (group,)
        for policy in POLICIES:
            rows = [index[case, seed, policy] for case, seed in product(cases, seeds)]
            ok = [r for r in rows if r["status"] == "OK"]
            for metric in METRICS:
                values = sorted(
                    r["metrics"][metric] for r in ok if r["metrics"][metric] is not None
                )
                summary.append(
                    {
                        "scenario": group,
                        "policy": policy,
                        "metric": metric,
                        "expected": len(rows),
                        "failed_or_unmatched": len(rows) - len(ok),
                        "unavailable": len(ok) - len(values),
                        "n": len(values),
                        "mean": mean(values) if values else None,
                        "sd": stdev(values) if len(values) > 1 else None,
                        "p95": values[math.ceil(0.95 * len(values)) - 1] if values else None,
                    }
                )
        for (policy, reference), metric in product(COMPARISONS, METRICS):
            result = paired(
                [
                    [(index[c, s, policy], index[c, s, reference], metric) for c in cases]
                    for s in seeds
                ]
            )
            comparisons.append(
                {
                    "scenario": group,
                    "policy": policy,
                    "reference": reference,
                    "metric": metric,
                    **result,
                }
            )
    return summary, comparisons


def raw_tables(index):
    runs = []
    legs = []
    for (scenario, seed, policy), r in sorted(index.items()):
        key = {"scenario": scenario, "seed": seed, "policy": policy}
        runs.append(
            {
                **key,
                "status": r["status"],
                "error": r.get("error"),
                "realization": r.get("realization"),
                **{k: r.get("input", {}).get(k) for k in INPUTS},
                **{k: r.get("decision", {}).get(k) for k in DECISIONS},
                **{k: r.get("metrics", {}).get(k) for k in METRICS},
            }
        )
        if r["status"] == "OK":
            for ev, record in r["raw"]["evs"].items():
                legs.append(
                    {
                        **key,
                        "ev": ev,
                        "original_route": record["path"][0],
                        "final_route": record["path"][-1],
                        "dispatch_to_scene_s": record["scene"] - record["dispatch"],
                        "pickup_s": record["pickup"] - record["scene"],
                        "scene_to_hospital_s": record["hospital"] - record["pickup"],
                        "ev_stopped_s": record["waiting"],
                    }
                )
    return runs, legs


def field_audit(path=FIELD):
    """No reviewed mapping from this synthetic corridor to a field ROI exists."""
    holdout = [s for s in json.loads(path.read_bytes())["sessions"] if s["split"] == "test"]
    real = [s for s in holdout if s["mode"] == "HCMC_FIELD"]
    return {
        "status": "BLOCKED_EXTERNAL" if not real else "UNMATCHED_ROI",
        "manifest_sha256": base.digest(path.read_bytes()),
        "test_sessions": len(holdout),
        "field_test_sessions": len(real),
        "matched_frames": 0,
        "count_mae": None,
        "queue_mae_m": None,
    }


def report(folder):
    manifest = json.loads((folder / "manifest.json").read_bytes())
    index = validate(manifest, prior.read_rows(folder / "attempts.jsonl"))
    runs, legs = raw_tables(index)
    seeds = manifest["seeds"]
    summary, comparisons = tables(index, seeds)
    diversion = [
        {
            "policy": p,
            "metric": m,
            "contrast": "full_compliance - poor_compliance",
            **paired(
                [
                    [(index["full_compliance", s, p], index["poor_compliance", s, p], m)]
                    for s in seeds
                ]
            ),
        }
        for p, m in product(POLICIES, METRICS)
    ]
    for name, rows in (
        ("runs", runs),
        ("legs", legs),
        ("summary", summary),
        ("paired", comparisons),
        ("diversion", diversion),
    ):
        if rows:
            # Keep calculations at full precision and round only serialized floats.
            prior.write_csv(
                folder / (name + ".csv"),
                [
                    {k: round(v, 8) if isinstance(v, float) else v for k, v in row.items()}
                    for row in rows
                ],
            )
        else:
            (folder / (name + ".csv")).write_text("", encoding="utf8")
    for name, metric, title in (
        ("scene", "dispatch_to_scene_s", "Time from dispatch to scene"),
        ("side", "side_p95_wait_s", "Side approach P95 waiting time"),
        ("hospital", "scene_to_hospital_s", "Travel from pickup to hospital"),
    ):
        (folder / (name + ".svg")).write_text(
            prior.plot(comparisons, metric, title, group="CORE"), encoding="utf8", newline="\n"
        )
    ok = [r for r in runs if r["status"] == "OK"]
    audit = {
        "status_counts": dict(Counter(r["status"] for r in runs)),
        "unique_sumo_outcomes": sum(r["realization"] == r["policy"] for r in ok),
        "ppo_reviews": dict(Counter(r["review"] for r in ok if r["policy"] == "B6")),
        "safety_violations": sum(
            r["safety_violations"] for r in ok if r["realization"] == r["policy"]
        ),
        "field": field_audit(),
    }
    (folder / "audit.json").write_text(
        json.dumps(audit, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    print(json.dumps(audit))
    if len(ok) != len(runs) or audit["safety_violations"]:
        raise SystemExit(
            "Incomplete or unsafe benchmark. Inspect runs.csv before interpreting comparisons."
        )
