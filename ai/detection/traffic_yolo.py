"""T89 offline audit, train, evaluation and export for reviewed traffic samples."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

from ai.detection.camera_perception import CLASSES, MODEL, MODEL_DIR
from ai.detection.traffic_dataset import (
    DEFAULT,
    ROOT,
    Box,
    audit,
    check_rect,
    digest,
    image_for,
    prepare,
)
from ai.detection.traffic_metrics import score
from ai.detection.yolo_detector import Detection

SEED = 89


def checkpoint() -> Path:
    entry = json.loads((MODEL_DIR / "weights_manifest.json").read_bytes())["camera_detectors"][
        MODEL
    ]
    path = MODEL_DIR / entry["filename"]
    if (
        not path.is_file()
        or path.stat().st_size != entry["size_bytes"]
        or digest(path) != entry["sha256"]
    ):
        raise ValueError("Missing or unverified YOLO11s baseline")
    return path


def load(path: Path):
    os.environ["YOLO_OFFLINE"] = "true"
    os.environ["YOLO_AUTOINSTALL"] = "false"
    from ultralytics import YOLO

    if not path.is_file():
        raise ValueError("Missing local checkpoint")
    return YOLO(str(path), task="detect")


def save(path: Path, value: dict):
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
        newline="\n",
    )


def private_run(directory: Path | None) -> Path:
    if directory is None or directory.resolve().is_relative_to(ROOT):
        raise ValueError("Specify --run in private storage outside the repository")
    return directory.resolve()


def prepared_hashes(work: Path) -> dict:
    """Include training inputs only. Ultralytics generates its own cache files."""
    data = work / "data"
    return {
        path.relative_to(data).as_posix(): digest(path)
        for path in sorted(data.rglob("*"))
        if path.is_file() and path.suffix != ".cache"
    }


def train(path, manifest, review, directory, device, epochs, batch, resume):
    if review["training_status"] != "ELIGIBLE":
        raise ValueError("BLOCKED_EXTERNAL: " + ", ".join(review["gaps"]))
    work = private_run(directory)
    if path.resolve().is_relative_to(ROOT):
        raise ValueError("Use a reviewed private dataset outside the repository")
    initial = checkpoint()
    plan = {
        "manifest_sha256": review["manifest_sha256"],
        "base_sha256": digest(initial),
        "classes": list(CLASSES),
        "epochs": epochs,
        "batch": batch,
        "seed": SEED,
        "imgsz": 640,
    }
    record = work / "plan.json"
    weights = work / "detector/weights"
    if resume:
        plan["inputs"] = prepared_hashes(work)
        if json.loads(record.read_bytes()) != plan or (work / "completed.json").exists():
            raise ValueError("Cannot resume a different or completed run")
        if not (weights / "last.pt").is_file():
            raise ValueError("No local training checkpoint to resume")
        model = load(weights / "last.pt")
        model.train(resume=True, device=device)
    else:
        work.mkdir(parents=True, exist_ok=False)
        config = prepare(path.parent, manifest, work / "data")
        plan["inputs"] = prepared_hashes(work)
        save(record, plan)
        model = load(initial)
        model.train(
            data=str(config),
            project=str(work),
            name="detector",
            epochs=epochs,
            batch=batch,
            imgsz=640,
            seed=SEED,
            device=device,
            workers=0,
            deterministic=True,
            amp=False,
            save=True,
            save_period=1,
            plots=False,
        )
    best = weights / "best.pt"
    save(work / "completed.json", dict(plan, best_sha256=digest(best), device=device))
    return {"status": "TRAINED", "best_sha256": digest(best)}


def candidate(directory: Path, review: dict):
    work = private_run(directory)
    record = json.loads((work / "completed.json").read_bytes())
    weights = work / "detector/weights/best.pt"
    if (
        review["training_status"] != "ELIGIBLE"
        or record["manifest_sha256"] != review["manifest_sha256"]
        or record["base_sha256"] != digest(checkpoint())
        or record["best_sha256"] != digest(weights)
    ):
        raise ValueError("Checkpoint and frozen split do not match")
    return weights


def measure(model, images, truth, device, repeats=1):
    if not images:
        return None
    indices = {name: idx for idx, name in model.names.items()}
    ids = [indices[name] for name in CLASSES]

    def predict(image):
        result = model.predict(
            image,
            classes=ids,
            conf=0.001,
            iou=0.45,
            imgsz=640,
            device=device,
            verbose=False,
            save=False,
        )[0]
        return [
            Detection(tuple(row[:4]), row[4], int(row[5]), result.names[int(row[5])])
            for row in result.boxes.data.cpu().tolist()
        ]

    predict(images[0])
    start = time.perf_counter()
    for _ in range(repeats):
        predictions = [predict(img) for img in images]
    elapsed = time.perf_counter() - start
    return {
        **score(truth, predictions),
        "timed_frames": repeats * len(images),
        "elapsed_s": elapsed,
        "fps": repeats * len(images) / elapsed,
    }


def evaluate(path, manifest, review, directory, device, reference):
    baseline = checkpoint()
    model = load(baseline)
    import torch
    import ultralytics

    rows = manifest.splits["test"]
    images = [image_for(path.parent, r) for r in rows]
    truth = [r.boxes for r in rows]
    result = {
        "baseline": MODEL,
        "sha256": digest(baseline),
        "device": device,
        "torch": torch.__version__,
        "ultralytics": ultralytics.__version__,
        "confidence_floor": 0.001,
        "operating_confidence": 0.25,
        "nms_iou": 0.45,
        "held_out": {"pretrained": measure(model, images, truth, device), "fine_tuned": None},
    }
    if directory:
        best = candidate(directory, review)
        tuned = load(best)
        if tuple(tuned.names.values()) != CLASSES:
            raise ValueError("Unexpected detector class mapping")
        result["held_out"]["fine_tuned"] = measure(tuned, images, truth, device)
        result["candidate_sha256"] = digest(best)
    if reference:
        spec = json.loads(DEFAULT.with_name("reference.json").read_bytes())
        bus = Path(ultralytics.__file__).parent / "assets/bus.jpg"
        if digest(bus) != spec["sha256"]:
            raise ValueError("Reference photograph mismatch")
        with Image.open(bus) as original:
            check_rect(spec["roi"], *original.size)
            image = original.crop(spec["roi"])
        boxes = [Box.model_validate_json(json.dumps(b)) for b in spec["boxes"]]
        for box in boxes:
            check_rect(box.xyxy, *image.size)
        result["diagnostic_only"] = {
            **spec,
            "pretrained": measure(model, [image], [boxes], device, 5),
        }
    return result


def inventory():
    samples = list((ROOT / "data/processed/yolo/images").glob("*/*.jpg"))
    uniform = 0
    for path in samples:
        with Image.open(path) as img:
            uniform += int(all(lo == hi for lo, hi in img.convert("RGB").getextrema()))
    return {"legacy_images": len(samples), "uniform_images": uniform, "included_in_T89": False}


def export(directory, review, device, use_best):
    work = private_run(directory)
    source = candidate(work, review) if use_best else checkpoint()
    folder = work / ("export-best" if use_best else "export-pretrained")
    folder.mkdir(parents=True, exist_ok=False)
    local = folder / source.name
    shutil.copyfile(source, local)
    output = Path(load(local).export(format="torchscript", imgsz=640, device=device))
    return {
        "source_model": "fine_tuned" if use_best else MODEL,
        "source_sha256": digest(source),
        "file": output.name,
        "sha256": digest(output),
        "size_bytes": output.stat().st_size,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["audit", "train", "eval", "export"])
    parser.add_argument("--manifest", type=Path, default=DEFAULT)
    parser.add_argument("--grants", type=Path, help="Private T70 field grant ledger")
    parser.add_argument("--run", type=Path, help="Private run directory outside Git")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--device", default="cpu", help="cpu or CUDA device index")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--reference", action="store_true", help="Also check the package reference image"
    )
    parser.add_argument(
        "--best", action="store_true", help="Export the reviewed run's best checkpoint"
    )
    args = parser.parse_args()
    if args.epochs < 1 or args.batch < 1 or (args.device != "cpu" and not args.device.isdecimal()):
        parser.error("Use positive epochs and batch, device cpu or a GPU index")
    if (
        (args.best and args.command != "export")
        or (args.reference and args.command != "eval")
        or (args.resume and args.command != "train")
    ):
        parser.error("Use --best with export, --reference with eval and --resume with train")
    try:
        manifest, review = audit(args.manifest, args.grants)
        report = {
            "started_utc": datetime.now(timezone.utc).isoformat(),
            "command": args.command,
            "review": review,
            "seed": SEED,
        }
        if args.command == "audit":
            report["inventory"] = inventory()
        elif args.command == "train":
            report["training"] = train(
                args.manifest,
                manifest,
                review,
                args.run,
                args.device,
                args.epochs,
                args.batch,
                args.resume,
            )
        elif args.command == "eval":
            report["evaluation"] = evaluate(
                args.manifest, manifest, review, args.run, args.device, args.reference
            )
        else:
            report["export"] = export(args.run, review, args.device, args.best)
        if args.output:
            save(args.output, report)
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, OSError, ImportError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
