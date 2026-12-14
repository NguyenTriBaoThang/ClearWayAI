"""Collect or verify T110 local evidence. Never contact field services or publish."""

import argparse
import hashlib
import json
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from scripts.audit_visual_fidelity_and_fps import PERFORMANCE_BUDGETS
from scripts.check_progress import results
from scripts.package_release import OFFLINE_ARCHIVE, REPO_ROOT, deliverable_bytes, offline_demo
from scripts.system_qa import compare_dashboard

REPORTS = REPO_ROOT / "docs/v2/task-reports"
LEDGER = REPORTS / "T110/acceptance.json"
# Each entry names the implementation, the pytest module and its measured report.
MODULES = {
    "dispatch_lock": ("controller/scheduler/dispatch_planner.py", "dispatch_planner_v2", 72),
    "gis": ("controller/routing/gis_router.py", "gis_routing_v2", 63),
    "scene_zone": ("controller/mission/scene_zone.py", "dispatch_planner_v2", 64),
    "inflow_gate": ("controller/scheduler/inflow_gating.py", "inflow_gating_v2", 74),
    "downstream": ("controller/scheduler/link_storage.py", "link_storage_v2", 73),
    "handover": ("controller/scheduler/corridor_readiness.py", "dispatch_planner_v2", 77),
    "safety": ("controller/safety/signal_safety_gateway.py", "signal_safety_gateway", 78),
    "sumo": ("simulation/experiments/hcmc_corridor.py", "hcmc_corridor_v2", 79),
    "contracts": ("apps/api/src/compat.py", "compat_v2", 87),
    "camera": ("apps/api/src/camera_providers.py", "camera_ingestion_v2", 88),
    "detector": ("ai/detection/traffic_yolo.py", "traffic_yolo_v2", 89),
    "congestion": ("apps/api/src/routers/cameras.py", "camera_congestion_v2", 90),
    "training": ("ai/clearance/plan_models.py", "plan_clearance_v2", 91),
    "forecast": ("controller/mission/dispatch_forecast.py", "dispatch_forecast_v2", 92),
    "routing": ("controller/routing/traffic_route.py", "traffic_routing_v2", 93),
    "drain_gate": ("controller/scheduler/rolling_gate_drain.py", "rolling_gate_drain_v2", 94),
    "feeder": ("controller/vms/feeder.py", "feeder_diversion_v2", 95),
    "two_legs": ("controller/mission/dispatch_mission.py", "dispatch_mission_v2", 96),
    "multi_ev": ("controller/scheduler/mission_arbitration.py", "mission_arbitration_v2", 97),
    "recovery": ("controller/mission/journal.py", "watchdog_v2", 98),
    "advisory": ("controller/vms/network_advisory.py", "network_advisory_v2", 99),
    "twin": ("apps/web/src/features/digital-twin/HcmcTwin.tsx", "hcmc_twin_v2", 100),
    "projection": ("ai/localization/observation_layer.py", "camera_observation_layer_v2", 101),
    "wall": ("apps/web/src/features/cameras/CameraWall.tsx", "camera_ingestion_v2", 102),
    "shadow": ("apps/api/src/shadow_pilot.py", "shadow_pilot_v2", 103),
    "ppo": ("ai/rl/train_sumo.py", "ppo_sumo_v2", 104),
    "benchmark": ("simulation/experiments/final_benchmark.py", "final_benchmark_v2", 105),
    "qa": ("scripts/system_qa.py", "system_qa_v2", 106),
    "hardware_emulator": ("controller/hardware/esp32_bridge.py", "esp32_hardware_bridge", 107),
    "player": ("apps/web/public/demo/player.js", "integrated_demo_v2", 107),
    "installation": ("scripts/local_stack.py", "local_stack_v2", 108),
    "docs": ("docs-site/src/data/docsContent.ts", "documentation_v2", 109),
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(tests):
    entries = {}
    for key, (code, test, task) in MODULES.items():
        suite = f"tests/test_{test}.py"
        record = tests.get(suite, {})
        ok = record.get("passed", 0) > 0 and not record["failed"] and not record["skipped"]
        hashes = {}
        for name in (code, suite, f"docs/v2/task-reports/T{task}.md"):
            data = deliverable_bytes(REPO_ROOT / name)
            if not data:
                raise ValueError(f"Empty evidence: {name}")
            hashes[name] = hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()
        entries[key] = {"local_tests": "PASS" if ok else "FAIL", "sha256_lf": hashes}
    return entries


def rendering(render):
    frames = render["samples"]
    measured = {
        "min_acceptable_fps": render["fps"],
        "max_frame_render_ms": max(f["cpuRenderMs"] for f in frames),
        "max_draw_calls": max(f["calls"] for f in frames),
        "max_triangles": max(f["triangles"] for f in frames),
    }
    return evaluate_limits(measured)


def evaluate_limits(measured):
    if set(measured) != set(PERFORMANCE_BUDGETS) - {"target_fps"}:
        raise ValueError("Incomplete performance measurements")
    failed = [
        key
        for key, value in measured.items()
        if not (
            value >= PERFORMANCE_BUDGETS[key]
            if key == "min_acceptable_fps"
            else 0 <= value <= PERFORMANCE_BUDGETS[key]
        )
    ]
    return {"limits": PERFORMANCE_BUDGETS, "measured": measured, "failed": failed}


def passed(suites):
    return bool(suites) and all(
        row["passed"] > 0 and not row["failed"] and not row["skipped"] for row in suites.values()
    )


def verdict(record):
    checks = record["offline_checks"]
    ready = (
        all(
            checks.get(k) == "PASS"
            for k in (
                "installation",
                "smoke",
                "browser",
                "player",
                "web",
                "documentation",
                "benchmark",
                "rendering",
                "regression",
                "dependency_review",
                "operator_acceptance",
                "visual_acceptance",
            )
        )
        and passed(record["tests"])
        and all(record["modules"].get(k, {}).get("local_tests") == "PASS" for k in MODULES)
    )
    # Field acceptance needs a separate review of permits and real measurements.
    return {"PRODUCT_RELEASE_READY": ready, "LIVE_INTEGRATION_READY": False}


def log(path):
    data = path.read_bytes()
    return data.decode("utf-16" if data.startswith(b"\xff\xfe") else "utf-8-sig")


def collect(folder: Path, browser_dir: Path):
    tests = results(folder / "regression.xml")
    modules = inventory(tests)
    smoke = [json.loads(line) for line in log(folder / "smoke.txt").splitlines() if line.strip()]
    profiles = {
        r["mode"] for r in smoke if r["event"] == "smoke_pass" and r["source"] == "DEMO_FIXTURE"
    }
    evidence = browser_dir / "journey.json"
    journey = json.loads(evidence.read_bytes()) if evidence.exists() else None
    browser = json.loads((browser_dir / "browser.json").read_bytes())
    render = rendering(browser["render"])
    checksums = {
        name: digest(folder / "benchmark" / name) for name in ("paired.csv", "summary.csv")
    }
    web = log(folder / "web.txt")
    totals = {k: int(v) for k, v in re.findall(r"\b(tests|pass|fail|skipped) (\d+)", web)}
    review = json.loads((LEDGER.parent / "review.json").read_bytes())
    checks = {
        "installation": review["installation"],
        "documentation": review["documentation"],
        "dependency_review": review["dependency_review"],
        "operator_acceptance": review["operator_acceptance"],
        "visual_acceptance": review["visual_acceptance"],
    }

    def status(ok):
        return "PASS" if ok else "FAIL"

    checks.update(
        smoke=status(
            profiles == {"OBSERVE", "SIMULATION", "REPLAY"}
            and {"backup", "restore", "restart_restore_startup_error_pass"}
            <= {r["event"] for r in smoke}
        ),
        browser=status(
            journey is not None
            and all(
                journey[key] is True
                for key in ("multiEV", "reroute", "scene", "hospital", "recovery", "cancelled")
            )
            and journey["errors"] == []
            and browser["accessibility"]["violations"] == []
            and browser["staleCamera"] == "UNKNOWN_WITHOUT_PREVIEW"
        ),
        rendering=status(not render["failed"]),
        player=status("Local host and offline file passed" in log(folder / "player.txt")),
        web=status(
            totals.get("tests", 0) > 0
            and totals["pass"] == totals["tests"]
            and totals["fail"] == totals["skipped"] == 0
        ),
        benchmark=status(all(digest(REPORTS / "T105" / n) == h for n, h in checksums.items())),
        regression=status(passed(tests)),
    )
    player = offline_demo(OFFLINE_ARCHIVE, verify_only=True)
    return {
        "recorded_utc": datetime.now(timezone.utc).isoformat(),
        "candidate": review["candidate"],
        "scope": "LOCAL_SIMULATION_AND_REPLAY",
        "source": "DEMO_FIXTURE / ISOLATED_SUMO",
        "offline_checks": checks,
        "external": review["external"],
        "offline_zip_sha256": player,
        "benchmark_sha256": checksums,
        "junit_sha256": digest(folder / "regression.xml"),
        "tests": tests,
        "modules": modules,
        "web": totals,
        "smoke": smoke,
        "browser": {
            "browser_version": browser["browser"],
            "renderer": browser["render"]["renderer"],
            "journey": journey,
            "dashboard": compare_dashboard(browser_dir / "dashboard-1254.png"),
            "render": render,
            "accessibility": browser["accessibility"],
            "viewports": browser["viewports"],
            "stale_camera": browser["staleCamera"],
        },
    }


def verify(record):
    review = json.loads((LEDGER.parent / "review.json").read_bytes())
    for key, value in review.items():
        stored = record[key] if key in ("candidate", "external") else record["offline_checks"][key]
        if stored != value:
            raise ValueError(f"Review changed: {key}")
    if record["modules"] != inventory(record["tests"]):
        raise ValueError("Source, tests or task reports changed since review")
    for name in ("summary.csv", "paired.csv"):
        if digest(REPORTS / "T105" / name) != record["benchmark_sha256"][name]:
            raise ValueError("Rebuilt benchmark differs from T105")
    if not record["browser"]["journey"] and record["offline_checks"]["browser"] != "FAIL":
        raise ValueError("No completed browser journey")
    if record["decision"] != verdict(record):
        raise ValueError("Inconsistent release decision")
    render = record["browser"]["render"]
    if render != evaluate_limits(render["measured"]):
        raise ValueError("Inconsistent rendering assessment")
    with tempfile.TemporaryDirectory() as tmp:
        if offline_demo(Path(tmp) / "replay.zip") != record["offline_zip_sha256"]:
            raise ValueError("Portable demo differs from the reviewed package")
    if render["failed"] and record["offline_checks"]["rendering"] != "FAIL":
        raise ValueError("Rendering budget failure was suppressed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", type=Path)
    parser.add_argument("--browser-dir", type=Path)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    if args.collect:
        if not args.browser_dir:
            parser.error("--collect needs --browser-dir")
        record = collect(args.collect, args.browser_dir)
        record["decision"] = verdict(record)
        verify(record)
        LEDGER.parent.mkdir(exist_ok=True)
        LEDGER.write_text(
            json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf8", newline="\n"
        )
    else:
        record = json.loads(LEDGER.read_bytes())
        verify(record)
    print(json.dumps(record["decision"]))
    if args.strict and not record["decision"]["PRODUCT_RELEASE_READY"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
