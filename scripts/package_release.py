#!/usr/bin/env python3
"""Create or verify the local v0.2.0 documentation and operator review bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

RELEASE_VERSION = "v0.2.0"
RELEASE_STATUS = "PROPOSED"
DEMO_FILES = ("index.html", "demo.css", "player.js", "recording.js", "integration.js", "scene.js")
OFFLINE_ARCHIVE = REPO_ROOT / "dist" / f"ClearWayAI-{RELEASE_VERSION}-offline.zip"
CORE_DELIVERABLES = [
    "README.md",
    "CHANGELOG.md",
    "LICENSE",
    "package.json",
    "apps/web/demo.mjs",
    "apps/api/README.md",
    "apps/web/README.md",
    "controller/README.md",
    "simulation/README.md",
    "data/README.md",
    "ai/README.md",
    "models/README.md",
    "docs-site/README.md",
    "docs/v2/COMPLETION_MATRIX.md",
    "docs/v2/completion-matrix.md",
    "docs/v2/contracts.md",
    "docs/v2/camera-source-report.md",
    "models/T89-model-card.md",
    "models/T90-model-card.md",
    "simulation/experiments/plan_clearance_episodes.json",
    "simulation/experiments/uncertainty_episodes.json",
    "models/clearance/plan_v2/uncertainty/calibration.json",
    "models/clearance/plan_v2/uncertainty/calibration.sha256",
    "models/clearance/plan_v2/uncertainty/evaluation.json",
    "docs/v2/task-reports/T92-1440.png",
    "docs/v2/task-reports/T92-390.png",
    "docs/v2/task-reports/T93-review.png",
    "docs/v2/task-reports/T93-routing.json",
    "models/clearance/plan_v2/eta_regression.json",
    "simulation/experiments/rolling_gate_drain_results.json",
    "docs/v2/task-reports/T94-review.png",
    "docs/v2/task-reports/T94-mobile.png",
    "simulation/experiments/diversion_results.json",
    "docs/v2/task-reports/T95-map.png",
    "docs/v2/task-reports/T95-replay.png",
    "docs/v2/task-reports/T96-scene.png",
    "docs/v2/task-reports/T96-legs.png",
    "simulation/experiments/mission_arbitration_results.json",
    "docs/v2/task-reports/T97-arbitration.png",
    "docs/v2/task-reports/T97-mobile.png",
    *[
        f"models/clearance/plan_v2/{name}"
        for name in (
            "MODEL_CARD.md",
            "registry.json",
            "schema.json",
            "evaluation.json",
            "scaler.json",
            "discharge.json",
            "gru.npz",
            "xgboost.ubj",
        )
    ],
    "data/pilots/congestion_v2/layouts.json",
    "data/pilots/hcmc_v2/ANNOTATION_GUIDE.md",
    "data/pilots/hcmc_v2/manifest.json",
    "docs/v2/task-reports/T90-comparison.json",
    "docs/v2/task-reports/T90-dispatch.png",
    "docs/v2/task-reports/T90-dashboard.png",
    "data/pilots/yolo_v2/DATASET_CARD.md",
    "data/pilots/yolo_v2/manifest.schema.json",
    "data/pilots/yolo_v2/manifest.json",
    "data/pilots/yolo_v2/reference.json",
    "docs/v2/task-reports/T89-audit.json",
    "docs/v2/task-reports/T89-baseline.json",
    "docs/v2/task-reports/T89-export.json",
    "docs/v2/task-reports/T88-sample.json",
    "docs/v2/task-reports/T88-dispatch.png",
    "docs/v2/task-reports/T88-dashboard.png",
    "docs/v2/task-reports/T87-regression.json",
    "docs/v2/architecture.md",
    "docs/v2/operations.md",
    "docs/v2/api.md",
    "docs/v2/validation.md",
    "docs/v2/safety.md",
    "docs/v2/release.md",
    "docs/v2/research-plan.md",
    "docs/v2/field-pilot.md",
    "docs/v2/shadow-pilot.md",
    "docs/v2/task-reports/T103.md",
    "docs/v2/task-reports/T104.md",
    "docs/v2/task-reports/T104-curves.svg",
    "docs/v2/task-reports/T105.md",
    "docs/v2/task-reports/T106.md",
    "docs/v2/T107-operator.md",
    "docs/v2/task-reports/T107.md",
    "docs/v2/task-reports/T107/capture.json",
    "docs/v2/task-reports/T107/pair.png",
    "docs/v2/task-reports/T107/finish.png",
    "docs/v2/task-reports/T108.md",
    "assets/README.md",
    "docs/adr/README.md",
    "hardware/README.md",
    "notebooks/README.md",
    "packages/shared/README.md",
    "scripts/README.md",
    "simulation/baselines/README.md",
    "simulation/scenarios/README.md",
    "simulation/sumo/README.md",
    "simulation/traci/README.md",
    "tests/README.md",
    "docs/adr/0007-source-clocks.md",
    "docs/v2/task-reports/T109.md",
    "docs/v2/RELEASE-NOTES.md",
    "docs/v2/task-reports/T110.md",
    *[
        f"docs/v2/task-reports/T110/{name}"
        for name in (
            "acceptance.json",
            "attempts.json",
            "browser.json",
            "dashboard-1254.png",
            "dashboard-390.png",
            "journey.json",
            "reproduce.md",
            "review.json",
        )
    ],
    "scripts/final_acceptance.py",
    "scripts/package_release.py",
    "tests/test_final_acceptance_v2.py",
    "tests/test_technical_documentation_sync.py",
    "apps/web/tests/traffic-routing.mjs",
    "docs/v2/task-reports/T109-portal.png",
    "docs/v2/overview.md",
    "docs/v2/user-guide.md",
    "docs/v2/dossier.md",
    "docs/v2/reproduction.md",
    "docs/v2/readiness.md",
    "docs/v2/PR-DRAFT.md",
    "docs/v2/RELEASE-DRAFT.md",
    "docs/v2/task-reports/T108/smoke.jsonl",
    "docs/v2/local-deployment.md",
    "requirements-runtime.lock",
    *[
        f"docs/v2/task-reports/T106/{name}"
        for name in (
            "results.json",
            "verification.json",
            "audited.txt",
            "before.png",
            "dashboard-1254.png",
            "dashboard-390.png",
            "legs.png",
        )
    ],
    *[
        f"docs/v2/task-reports/T105/{name}"
        for name in (
            "manifest.json",
            "attempts.jsonl",
            "runs.csv",
            "legs.csv",
            "summary.csv",
            "paired.csv",
            "diversion.csv",
            "audit.json",
            "scene.svg",
            "hospital.svg",
            "side.svg",
        )
    ],
    "simulation/experiments/ppo_rollouts.json",
    "models/rl/t104/evaluation.json",
    *[f"models/rl/t104/ppo-{seed}.json" for seed in (104, 204, 304)],
    "packages/shared/schemas/ShadowApproval.json",
    "packages/shared/schemas/ShadowObservation.json",
    "data/pilots/shadow_v1/samples.json",
    "docs/v2/T86-design.json",
    "docs/v2/source_audit.md",
    "docs/v2/T84-operator.md",
    "docs/v2/task-reports/T83/manifest.json",
    "docs/v2/task-reports/T83/paired.csv",
    "docs/v2/task-reports/T83/runs.csv",
    "docs/v2/task-reports/T84-pair.png",
    "docs/v2/task-reports/T84-mobile.png",
    "docs/v2/task-reports/T84-finish.png",
    "docs/v2/task-reports/T85-portal.png",
    *[f"docs/v2/task-reports/T{i}.md" for i in range(61, 103)],
    *[f"apps/web/public/demo/{name}" for name in DEMO_FILES],
]


def deliverable_bytes(path: Path) -> bytes:
    """Hash and archive Git LF text consistently across Windows and Linux."""
    data = path.read_bytes()
    if (
        path.suffix
        in {
            ".py",
            ".js",
            ".mjs",
            ".css",
            ".html",
            ".md",
            ".json",
            ".jsonl",
            ".csv",
            ".txt",
            ".svg",
            ".lock",
            ".sha256",
        }
        or path.name == "LICENSE"
    ):
        return data.replace(b"\r\n", b"\n")
    return data


def verify_deliverables() -> dict[str, dict[str, str | int]]:
    """Verify that all core deliverables exist and compute their sizes and hashes."""
    manifest_entries: dict[str, dict[str, str | int]] = {}
    missing_files: list[str] = []

    for rel_path in CORE_DELIVERABLES:
        full_path = REPO_ROOT / rel_path
        if not full_path.is_file() or not full_path.stat().st_size:
            missing_files.append(rel_path)
            continue

        data = deliverable_bytes(full_path)
        manifest_entries[rel_path] = {
            "size_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }

    if missing_files:
        print(f"❌ Error: Missing {len(missing_files)} core deliverable(s):")
        for m in missing_files:
            print(f"  - {m}")
        sys.exit(1)

    return manifest_entries


def manifest_content(manifest_entries):
    # Preserve the proposed version status while reporting acceptance separately.
    ledger = json.loads((REPO_ROOT / "docs/v2/task-reports/T110/acceptance.json").read_bytes())
    return {
        "candidate": ledger["candidate"],
        "PRODUCT_RELEASE_READY": ledger["decision"]["PRODUCT_RELEASE_READY"],
        "LIVE_INTEGRATION_READY": ledger["decision"]["LIVE_INTEGRATION_READY"],
        "offline_checks": ledger["offline_checks"],
        "offline_zip": {"name": OFFLINE_ARCHIVE.name, "sha256": ledger["offline_zip_sha256"]},
        "blocked_external": [item["area"] for item in ledger["external"]],
        "project": "ClearWayAI",
        "release_version": RELEASE_VERSION,
        "status": RELEASE_STATUS,
        "scope": "Local simulation, documentation and offline operator review",
        "field_access": "BLOCKED_EXTERNAL",
        "operator_signoff": "PENDING",
        "hash_basis": "SHA-256 of archive entries with LF text",
        "deliverables_count": len(manifest_entries),
        "files": manifest_entries,
    }


def generate_release_manifest(manifest_entries, output_path: Path) -> dict:
    manifest_data = manifest_content(manifest_entries)
    manifest_data["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest_data, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"✅ Generated release manifest: {output_path} ({len(manifest_entries)} files)")
    return manifest_data


def create_distribution_zip(
    output_zip: Path, manifest_entries: dict[str, dict[str, str | int]]
) -> None:
    """Create a standalone ZIP archive containing all verified deliverables."""
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel_path in manifest_entries:
            src_path = REPO_ROOT / rel_path
            zf.writestr(f"ClearWayAI-{RELEASE_VERSION}/{rel_path}", deliverable_bytes(src_path))

    print(f"📦 Created release archive: {output_zip} ({output_zip.stat().st_size / 1024:.1f} KB)")


def offline_demo(path: Path, verify_only: bool = False) -> str:
    """Portable, byte-reproducible T107 player. No workspace traversal or secrets."""
    assets = {
        name: deliverable_bytes(REPO_ROOT / "apps/web/public/demo" / name) for name in DEMO_FILES
    }
    integration = json.loads(
        assets["integration.js"]
        .decode()
        .removeprefix("window.clearwayIntegration = ")
        .strip()
        .removesuffix(";")
    )
    if (
        integration["mode"] != "ISOLATED_SUMO"
        or integration["led"]["mode"] != "EMULATOR"
        or hashlib.sha256(assets["recording.js"].strip()).hexdigest()
        != integration["recording_sha256"]
    ):
        raise ValueError("Mismatched offline demo inputs")
    assets["LICENSE"] = deliverable_bytes(REPO_ROOT / "LICENSE")
    assets["README.txt"] = (
        "ClearWay AI · " + RELEASE_VERSION + " · REPLAY\n"
        "Giải nén toàn bộ, mở index.html trong Chrome và bấm Phát ở tốc độ 1×.\n"
        "Camera tổng hợp và ESP32 giả lập. Không điều khiển giao thông thật.\n"
        "Extract all files, open index.html in Chrome and select Play at 1×.\n"
        "Synthetic camera and emulated ESP32. No real traffic control.\n"
    ).encode()
    assets["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in assets.items()
    ).encode()
    if not verify_only:
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w") as archive:
            for name, body in assets.items():
                entry = zipfile.ZipInfo(name)
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, body)
    with zipfile.ZipFile(path) as archive:
        if archive.namelist() != list(assets) or any(
            archive.read(k) != v for k, v in assets.items()
        ):
            raise ValueError("Offline archive verification failed")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description="Review ClearWayAI v0.2.0 proposed deliverables.")
    parser.add_argument(
        "--manifest-output",
        type=Path,
        default=REPO_ROOT / "release_manifest.json",
        help="Path where release_manifest.json should be written.",
    )
    parser.add_argument(
        "--create-archive",
        action="store_true",
        help="Whether to create a distribution ZIP archive.",
    )
    parser.add_argument(
        "--archive-output",
        type=Path,
        default=REPO_ROOT / f"ClearWayAI-{RELEASE_VERSION}.zip",
        help="Path for distribution ZIP archive.",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify deliverables without writing files.",
    )

    parser.add_argument(
        "--offline-demo",
        action="store_true",
        help="Build only the portable T107 player under dist/",
    )
    args = parser.parse_args()
    if args.offline_demo:
        if args.create_archive:
            parser.error("Choose either the review archive or the offline demo")
        print(offline_demo(OFFLINE_ARCHIVE, args.verify_only), OFFLINE_ARCHIVE)
        return

    print(f"🔍 Validating ClearWayAI {RELEASE_VERSION} release deliverables...")
    manifest_entries = verify_deliverables()
    print(f"✅ All {len(manifest_entries)} core deliverables verified successfully!")

    if args.verify_only:
        stored = json.loads(args.manifest_output.read_bytes())
        if not stored.pop("generated_at_utc", None) or stored != manifest_content(manifest_entries):
            sys.exit(
                "Manifest differs from reviewed deliverables. Inspect changes before regenerating."
            )
        print("Manifest matches the proposal.")
    else:
        generate_release_manifest(manifest_entries, args.manifest_output)
        if args.create_archive:
            create_distribution_zip(args.archive_output, manifest_entries)


if __name__ == "__main__":
    main()
