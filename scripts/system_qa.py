"""T106 offline checks and process sampling for the local browser runner."""

import argparse
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]


def secret_scan() -> dict:
    """Scan Git worktree files. Never print or store matched values."""
    rules = {
        "private-key": rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----",
        "github-token": rb"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{80,})\b",
        "cloud-id": rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
        "operator-key": rb"""CLEARWAY_(?:DEMO|SHADOW)_OPERATOR_KEY\s*=\s*["']?[a-zA-Z0-9_-]{32,}""",
    }
    patterns = {name: re.compile(rule) for name, rule in rules.items()}
    files = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT
    )
    scanned, findings = 0, []
    for item in files.split(b"\0"):
        path = ROOT / item.decode("utf8")
        if not path.is_file() or path.is_symlink():
            continue
        with path.open("rb") as stream:
            if b"\0" in stream.read(8192):
                continue
            stream.seek(0)
            scanned += 1
            for number, line in enumerate(stream, 1):
                for name, check in patterns.items():
                    if check.search(line):
                        findings.append(
                            {
                                "file": path.relative_to(ROOT).as_posix(),
                                "line": number,
                                "rule": name,
                            }
                        )
    return {"text_files": scanned, "findings": findings}


def compare_dashboard(path: Path) -> dict:
    """No cropping, scaling, masking or invented pixel acceptance threshold."""
    from PIL import Image, ImageChops, ImageStat

    with (
        Image.open(ROOT / "assets/reference/dashboard-target.png") as target,
        Image.open(path) as shot,
    ):
        if target.size != shot.size:
            raise ValueError(f"Expected {target.size}, got {shot.size}")
        diff = ImageChops.difference(target.convert("RGB"), shot.convert("RGB"))
        red, green, blue = diff.split()
        same = ImageChops.lighter(ImageChops.lighter(red, green), blue).histogram()[0]
        return {
            "width": shot.width,
            "height": shot.height,
            "changed_percent": round(100 * (1 - same / (shot.width * shot.height)), 3),
            "rgb_mae": round(sum(ImageStat.Stat(diff).mean) / 3, 3),
        }


def test_summary(path: Path) -> dict:
    cases = ElementTree.parse(path).findall(".//testcase")
    if not cases:
        raise ValueError(f"Empty regression results in {path}")
    failures = [
        case.attrib["name"]
        for case in cases
        if case.find("failure") is not None or case.find("error") is not None
    ]
    skipped = sum(case.find("skipped") is not None for case in cases)
    return {
        "total": len(cases),
        "passed": len(cases) - len(failures) - skipped,
        "skipped": skipped,
        "failed": failures,
    }


def write_report(output: Path) -> None:
    from audit_visual_fidelity_and_fps import PERFORMANCE_BUDGETS

    def load(name):
        return json.loads((output / name).read_text(encoding="utf-8-sig"))

    pnpm = load("pnpm.json")
    packages = load("python.json")["dependencies"]
    browser = load("browser.json")
    samples = browser["render"]["samples"]
    if not samples:
        raise ValueError("Missing render metrics")
    measured = {
        "min_acceptable_fps": browser["render"]["fps"],
        "max_frame_render_ms": max(frame["cpuRenderMs"] for frame in samples),
        "max_draw_calls": max(frame["calls"] for frame in samples),
        "max_triangles": max(frame["triangles"] for frame in samples),
    }
    missed = [
        name
        for name, value in measured.items()
        if (
            value < PERFORMANCE_BUDGETS[name]
            if name.startswith("min_")
            else value > PERFORMANCE_BUDGETS[name]
        )
    ]
    report = {
        "regression": {f.stem: test_summary(f) for f in sorted(output.glob("regression*.xml"))},
        "dashboard": compare_dashboard(output / "dashboard-1254.png"),
        "browser": browser,
        "render_checks": {"limits": PERFORMANCE_BUDGETS, "measured": measured, "failed": missed},
        "journey": load("journey.json"),
        "api_process": load("process.json"),
        "pnpm": pnpm["metadata"]["vulnerabilities"],
        "advisories": [
            {
                key: a.get(key)
                for key in ("module_name", "severity", "github_advisory_id", "patched_versions")
            }
            | {"versions": sorted({f["version"] for f in a["findings"]})}
            for a in pnpm["advisories"].values()
        ],
        "pip_audit": {"checked": len(packages), "findings": sum(len(p["vulns"]) for p in packages)},
        "secret_scan": secret_scan(),
    }
    if not report["regression"]:
        raise ValueError("Missing regression*.xml")
    (output / "results.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )


def sample_api(pid: int, output: Path) -> None:
    """Sample the uvicorn process until the browser runner closes stdin."""
    import psutil

    process = psutil.Process(pid)
    stop = threading.Event()

    def listen() -> None:
        sys.stdin.read()
        stop.set()

    threading.Thread(target=listen, daemon=True).start()
    start = time.monotonic()
    initial = process.cpu_times()
    rss = []
    while True:
        rss.append(process.memory_info().rss)
        if stop.wait(0.25):
            break
    final = process.cpu_times()
    seconds = time.monotonic() - start
    cpu = final.user + final.system - initial.user - initial.system
    metrics = {
        "scope": "uvicorn PID only, 100% = one logical CPU",
        "samples": len(rss),
        "seconds": round(seconds, 2),
        "cpu_percent": round(cpu * 100 / seconds, 2),
        "peak_rss_mib": round(max(rss) / 2**20, 2),
    }
    (output / "process.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".clearway/t106"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sample", type=int)
    mode.add_argument("--secrets", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.sample:
        sample_api(args.sample, args.output)
    elif args.secrets:
        result = secret_scan()
        print(json.dumps(result))
        raise SystemExit(int(bool(result["findings"])))
    else:
        write_report(args.output)


if __name__ == "__main__":
    main()
