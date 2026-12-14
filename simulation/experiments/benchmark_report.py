"""Audit complete scenario-seed blocks, summarize paired deltas and write two SVG plots."""

import csv
import json
import math
from collections import defaultdict
from itertools import product
from statistics import mean, stdev
from xml.sax.saxutils import escape

from scipy.stats import t

METRICS = (
    "dispatch_to_scene_s",
    "ev_stopped_s",
    "scene_to_hospital_s",
    "civilian_avg_delay_s",
    "civilian_p95_delay_s",
    "max_side_queue",
    "spillback_s",
    "throughput_180s",
    "recovery_s",
    "false_ready_rate",
    "readiness_lead_s",
    "safety_violations",
    "compute_ms",
)
COMPARISONS = [(f"B{i}", "B0") for i in range(1, 6)] + [("B3", "B2"), ("B4", "B3"), ("B5", "B4")]


def write_csv(path, rows):
    with path.open("w", encoding="utf8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def interval(deltas):
    if not deltas:
        return None, None, None
    center = mean(deltas)
    if len(deltas) < 2:
        return center, None, None
    half = float(t.ppf(0.975, len(deltas) - 1)) * stdev(deltas) / math.sqrt(len(deltas))
    return center, center - half, center + half


def audit(manifest, rows):
    expected = set(product(manifest["scenarios"], manifest["seeds"], manifest["policies"]))
    if len(expected) != manifest["expected"]:
        raise ValueError("Invalid trial count in manifest")
    index = {}
    for row in rows:
        key = row["scenario"], row["seed"], row["policy"]
        if key not in expected or key in index:
            raise ValueError(f"Unexpected or duplicate trial {key}")
        if row["status"] == "OK":
            metrics = row["metrics"]
            if any(metrics[m] is not None and not math.isfinite(metrics[m]) for m in METRICS):
                raise ValueError(f"Nonfinite metric {key}")
        index[key] = row
    for case, seed, policy in sorted(expected - index.keys()):
        index[case, seed, policy] = {
            "scenario": case,
            "seed": seed,
            "policy": policy,
            "status": "MISSING",
            "error": "No run record",
        }
    for case, seed in product(manifest["scenarios"], manifest["seeds"]):
        block = [index[case, seed, p] for p in manifest["policies"]]
        valid = [r for r in block if r["status"] == "OK"]
        if any(r["input"] != valid[0]["input"] for r in valid):
            for row in valid:
                row["status"] = "UNMATCHED"
                row["error"] = "Demand or diversion differs within block"
    return index


def paired(manifest, index):
    comparisons = []
    for policy, reference in COMPARISONS:
        for case in [*manifest["scenarios"], "ALL"]:
            cases = manifest["scenarios"] if case == "ALL" else [case]
            for metric in METRICS:
                deltas = defaultdict(list)
                failed = unknown = 0
                for scene, seed in product(cases, manifest["seeds"]):
                    a, b = index[scene, seed, policy], index[scene, seed, reference]
                    if a["status"] != "OK" or b["status"] != "OK":
                        failed += 1
                        continue
                    x, y = a["metrics"][metric], b["metrics"][metric]
                    if x is None or y is None:
                        unknown += 1
                        continue
                    deltas[seed].append(x - y)
                # The same seed drives every scenario. Overall uncertainty uses seed means.
                center, low, high = interval([mean(ds) for ds in deltas.values()])
                comparisons.append(
                    {
                        "scenario": case,
                        "policy": policy,
                        "reference": reference,
                        "metric": metric,
                        "n_pairs": sum(map(len, deltas.values())),
                        "failed_or_unmatched": failed,
                        "unavailable": unknown,
                        "n_seeds": len(deltas),
                        "mean_delta": center,
                        "ci95_low": low,
                        "ci95_high": high,
                    }
                )
    return comparisons


def plot(rows, metric, title, *, group="ALL"):
    selected = [r for r in rows if r["metric"] == metric and r["scenario"] == group]
    extra = max(0, len(selected) - 8) * 39
    bound = max(
        [1]
        + [
            abs(r[k])
            for r in selected
            for k in ("ci95_low", "ci95_high", "mean_delta")
            if r[k] is not None
        ]
    )

    def x(v):
        return 384 + 226 * v / bound

    def label(px, y, value, size=14, color="#243952"):
        return f'<text x="{px}" y="{y}" font-size="{size}" fill="{color}">{escape(value)}</text>'

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 910 {460 + extra}" '
        'font-family="Segoe UI, sans-serif" role="img">',
        f"<title>{escape(title)}</title>",
        f'<rect width="910" height="{460 + extra}" fill="#fafcff"/>',
        label(24, 36, title, 23),
        label(24, 62, "Paired difference in seconds · 95% t interval across seed means"),
        label(24, 96, "Policy − reference", 13),
        label(650, 96, "Mean [95% CI] · pairs", 13),
        f'<path d="M384 102V{414 + extra}" stroke="#8997aa" stroke-dasharray="4 3"/>',
    ]
    for i, r in enumerate(selected):
        y = 122 + i * 39
        parts.append(label(24, y + 5, f"{r['policy']} − {r['reference']}"))
        m, lo, hi = (r[k] for k in ("mean_delta", "ci95_low", "ci95_high"))
        value = "Unavailable"
        if m is not None:
            value = f"{m:+.2f}"
            if lo is not None:
                parts.append(
                    f'<path d="M{x(lo):.2f} {y}H{x(hi):.2f}" stroke="#216899" stroke-width="3"/>'
                )
                value += f" [{lo:+.2f}, {hi:+.2f}]"
            parts.append(f'<circle cx="{x(m):.2f}" cy="{y}" r="5" fill="#087267"/>')
        parts.append(label(650, y + 5, f"{value} · {r['n_pairs']}"))
    parts.extend(
        [
            label(145, 439 + extra, f"−{bound:.2f}"),
            label(380, 439 + extra, "0"),
            label(587, 439 + extra, f"+{bound:.2f}"),
            "</svg>",
        ]
    )
    return "\n".join(parts) + "\n"


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


def incomplete_blocks(rows):
    return {
        (r["scenario"], r["seed"])
        for r in rows
        if r["status"] == "FAILED" and r["error"].startswith("ValueError: Incomplete at horizon,")
    }


def trials(folder):
    manifest = json.loads((folder / "manifest.json").read_bytes())
    records = read_rows(folder / "runs.jsonl")
    index = audit(manifest, records)
    extended = folder / "extended.jsonl"
    if extended.exists():
        allowed = incomplete_blocks(records)
        replacements = {}
        for row in read_rows(extended):
            key = row["scenario"], row["seed"], row["policy"]
            if (
                key[:2] not in allowed
                or key in replacements
                or key not in index
                or row["horizon_s"] != 2 * manifest["horizon_s"]
                or row["input"] != index[key]["input"]
            ):
                raise ValueError(f"Unmatched extension {key}")
            replacements[key] = row
        for block in {key[:2] for key in replacements}:
            keys = [(*block, p) for p in manifest["policies"]]
            if any(key not in replacements for key in keys):
                raise ValueError(f"Incomplete extension block {block}")
            if any(
                index[key]["status"] != "OK" and not incomplete_blocks([index[key]]) for key in keys
            ):
                raise ValueError(f"Cannot replace other failures in {block}")
            for key in keys:
                index[key] = replacements[key]
    return manifest, index


def report(folder):
    manifest, index = trials(folder)
    rows = []
    for (case, seed, policy), r in sorted(index.items()):
        row = {
            "scenario": case,
            "seed": seed,
            "policy": policy,
            "status": r["status"],
            "horizon_s": r.get("horizon_s", manifest.get("horizon_s")),
            "error": r.get("error", ""),
            "demand_sha256": r.get("input", {}).get("demand_sha256"),
            "gate_s": r.get("decision", {}).get("gate_s"),
            "drain_s": r.get("decision", {}).get("drain_s"),
        }
        rows.append(row | {m: r.get("metrics", {}).get(m) for m in METRICS})
    write_csv(folder / "runs.csv", rows)
    summary = []
    for policy in manifest["policies"]:
        valid = [r for r in rows if r["policy"] == policy and r["status"] == "OK"]
        for metric in METRICS:
            values = [r[metric] for r in valid if r[metric] is not None]
            summary.append(
                {
                    "policy": policy,
                    "metric": metric,
                    "n": len(values),
                    "mean": mean(values) if values else None,
                }
            )
    write_csv(folder / "means.csv", summary)
    results = paired(manifest, index)
    write_csv(folder / "paired.csv", results)
    for metric, name, title in [
        ("dispatch_to_scene_s", "scene", "Dispatch to scene"),
        ("civilian_avg_delay_s", "civilian", "Mean civilian delay"),
    ]:
        (folder / f"{name}.svg").write_text(plot(results, metric, title), encoding="utf8")
    failed = [r for r in rows if r["status"] != "OK"]
    violations = sum(r["safety_violations"] for r in rows if r["status"] == "OK")
    print(
        f"{len(rows)} scheduled, {len(failed)} missing/failed/unmatched, {violations} safety violations"
    )
    return not failed and not violations
