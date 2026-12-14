"""Install and run an isolated, single-worker ClearWay API on loopback."""

import argparse
import getpass
import hashlib
import json
import logging
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STATE = ROOT / ".clearway/profiles"
VENV = ROOT / ".venv-t108"
PROFILES = ("OBSERVE", "SIMULATION", "REPLAY")


def emit(event, **fields):
    print(
        json.dumps({"event": event, "timestamp": datetime.now(timezone.utc).isoformat(), **fields}),
        flush=True,
    )


def install():
    if sys.version_info[:2] != (3, 13):
        raise RuntimeError("Use CPython 3.13")
    python = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
    if (
        "include-system-site-packages = false"
        not in (VENV / "pyvenv.cfg").read_text(encoding="utf8").lower()
    ):
        raise RuntimeError("An isolated virtual environment is required")
    pip = [str(python), "-m", "pip"]
    subprocess.run(
        [
            *pip,
            "install",
            "--only-binary=:all:",
            "--no-deps",
            "-r",
            str(ROOT / "requirements-runtime.lock"),
        ],
        check=True,
    )
    subprocess.run([*pip, "check"], check=True)
    emit("installed", python=str(python))


def doctor():
    gpus = []
    nvidia = shutil.which("nvidia-smi")
    if nvidia:
        try:
            gpu = subprocess.run(
                [nvidia, "--query-gpu=name", "--format=csv,noheader"],
                timeout=5,
                capture_output=True,
                text=True,
                check=True,
            )
            gpus = gpu.stdout.splitlines()
        except (OSError, subprocess.SubprocessError):
            pass
    emit(
        "compute",
        system=platform.system(),
        machine=platform.machine(),
        python=platform.python_version(),
        logical_cpus=os.cpu_count(),
        nvidia=gpus or "UNKNOWN",
        runtime="CPU",
        sumo=bool(shutil.which("sumo")),
        netconvert=bool(shutil.which("netconvert")),
        node=bool(shutil.which("node")),
        free_gib=round(shutil.disk_usage(ROOT).free / 2**30, 1),
    )


def verify_model(path, entry):
    if not path.is_file() or path.stat().st_size != entry["size_bytes"]:
        raise ValueError("Missing model or size mismatch")
    if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
        raise ValueError("Model checksum mismatch")


def model(download):
    folder = ROOT / "models"
    manifest = json.loads((folder / "weights_manifest.json").read_bytes())
    entry = manifest["camera_detectors"]["yolo11s-coco"]
    target = folder / "yolo11s.pt"
    if (
        entry["filename"] != target.name
        or entry["source"]
        != "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11s.pt"
    ):
        raise ValueError("Unexpected model source")
    if download and not target.exists():
        import httpx

        with tempfile.TemporaryDirectory(dir=folder) as scratch:
            part = Path(scratch) / target.name
            with httpx.stream(
                "GET", entry["source"], follow_redirects=True, timeout=60
            ) as response:
                response.raise_for_status()
                with part.open("wb") as output:
                    for chunk in response.iter_bytes(65536):
                        if output.tell() + len(chunk) > entry["size_bytes"]:
                            raise ValueError("Model too large")
                        output.write(chunk)
            verify_model(part, entry)
            os.link(part, target)
    verify_model(target, entry)
    emit("model_verified", model=target.name, sha256=entry["sha256"])


def configure(profile, state, operator=False):
    if profile not in PROFILES or (operator and profile != "SIMULATION"):
        raise ValueError("Invalid deployment profile")
    key = getpass.getpass("Local simulation operator key: ") if operator else ""
    if operator and len(key.encode()) < 32:
        raise ValueError("Operator key too short")
    os.environ.update(
        CLEARWAY_LOCAL_PROFILE=profile,
        CLEARWAY_LOCAL_STATE=str(state),
        SAFETY_MODE=profile,
        SIMULATION_ONLY="true",
        DEMO_MODE="true",
        DATA_PROVENANCE="DEMO_FIXTURE",
        V2_CAMERA_INGESTION_ENABLED="false",
        CAMERA_GRANTS_FILE="",
        CAMERA_POLICY_JSON="{}",
        V2_REAL_ACTUATOR_ENABLED="false",
        CLEARWAY_SHADOW_APPROVAL_FILE="",
        CLEARWAY_SHADOW_OPERATOR_KEY="",
        CLEARWAY_DISPATCH_JOURNAL=str(state / profile / "dispatch.sqlite3"),
        CLEARWAY_DEMO_OPERATOR_KEY=key,
        API_HOST="127.0.0.1",
        ENVIRONMENT="development",
        YOLO_OFFLINE="true",
        YOLO_AUTOINSTALL="false",
        HF_HUB_OFFLINE="1",
    )


def serve(port):
    import uvicorn

    from apps.api.src.main import app
    from apps.api.src.observability import event, logger

    logger.handlers = [logging.StreamHandler(sys.stdout)]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    event("starting", port=port)
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            workers=1,
            access_log=False,
            log_level="warning",
            lifespan="on",
        )
    )
    try:
        server.run()
    except SystemExit as exc:
        raise RuntimeError("API startup failed") from exc
    if not server.started:
        raise RuntimeError("Lifespan startup failed")
    event("stopped")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("install")
    commands.add_parser("doctor")
    commands.add_parser("model").add_argument("--download", action="store_true")
    for name in ("serve", "init", "backup", "restore"):
        sub = commands.add_parser(name)
        sub.add_argument("--state", type=Path, default=DEFAULT_STATE)
        sub.add_argument("--profile", choices=PROFILES, required=True)
        if name == "serve":
            sub.add_argument("--operator", action="store_true")
            sub.add_argument("--port", type=int, default=8000)
        if name in ("backup", "restore"):
            sub.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "install":
            return install()
        if args.command == "doctor":
            return doctor()
        if args.command == "model":
            return model(args.download)
        state = args.state.resolve()
        configure(args.profile, state, getattr(args, "operator", False))
        if args.command == "serve":
            if not 1 <= args.port <= 65535:
                raise ValueError("Invalid port")
            return serve(args.port)
        if args.command == "init":
            from apps.api.src.database import db

            if db.db_path == ":memory:":
                raise RuntimeError("No managed database")
        else:
            from apps.api.src.local_state import copy_fixture

            source = state / args.profile / "synthetic.sqlite3"
            destination = args.file
            if args.command == "restore":
                source, destination = destination, source
            copy_fixture(source, destination, args.profile)
        emit(args.command, mode=args.profile, source="DEMO_FIXTURE")
    except Exception as exc:
        emit(
            "command_failed",
            command=args.command,
            mode=getattr(args, "profile", None),
            error=type(exc).__name__,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
