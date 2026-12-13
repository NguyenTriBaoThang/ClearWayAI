#!/usr/bin/env python3
"""
ClearWayAI - Unified Local Verification Runner
Runs all quality gates:
1. Markdown Documentation Links Check
2. System Specifications, ADRs, and Schemas Validation
3. Code Quality Linting (Ruff)
4. Static Typing Check (Mypy)
5. Comprehensive Automated Test Suite (Pytest)
"""

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent


def run_step(step_name: str, cmd: list[str], cwd: Path = ROOT_DIR) -> bool:
    print(f"\n>> Running [{step_name}]...")
    start_time = time.time()
    try:
        result = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        duration = time.time() - start_time
        if result.returncode == 0:
            print(f"  [{step_name}] PASSED ({duration:.2f}s)")
            if result.stdout.strip():
                lines = [line for line in result.stdout.strip().split("\n") if line.strip()]
                if lines:
                    print(f"     Output: {lines[-1]}")
            return True
        else:
            print(f"  [{step_name}] FAILED ({duration:.2f}s) with exit code {result.returncode}")
            if result.stdout:
                print("--- STDOUT ---")
                print(result.stdout[-1000:])
            if result.stderr:
                print("--- STDERR ---")
                print(result.stderr[-1000:])
            return False
    except FileNotFoundError as e:
        print(f"  [{step_name}] FAILED: tool not found ({e})")
        return False


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print("=" * 70)
    print("🚦 ClearWayAI - Monorepo Quality Gate Verification")
    print("=" * 70)

    stages = [
        ("Doc Links Verification", [sys.executable, "scripts/verify_markdown_links.py"]),
        (
            "System Spec & Schemas Invariants",
            [sys.executable, "-m", "pytest", "tests/test_system_spec_and_schemas.py", "-q"],
        ),
        ("Ruff Linter Check", [sys.executable, "-m", "ruff", "check", "."]),
        (
            "Mypy Typecheck (apps/api)",
            [sys.executable, "-m", "mypy", "--explicit-package-bases", "apps/api/src"],
        ),
        (
            "Pytest Test Matrix",
            [
                sys.executable,
                "-m",
                "pytest",
                "--import-mode=importlib",
                "tests/",
                "apps/api/tests/",
                "-q",
            ],
        ),
    ]

    all_passed = True
    results = []

    for name, cmd in stages:
        passed = run_step(name, cmd)
        results.append((name, passed))
        if not passed:
            all_passed = False

    print("\n" + "=" * 70)
    print("📋 Final Quality Gate Summary:")
    print("=" * 70)
    for name, passed in results:
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"  {status:8} | {name}")
    print("=" * 70)

    if all_passed:
        print("🎉 ALL GATES PASSED! Monorepo is compliant with CI/CD specifications.")
        return 0
    else:
        print("💥 Some checks failed. Please review errors above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
