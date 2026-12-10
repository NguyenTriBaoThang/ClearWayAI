"""Annotate an authorized local reference frame and export a validated camera ROI profile."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

from ai.calibration.camera_roi import ROIProfile, patch_signature, validate_polygon


def draw_regions(image: Image.Image) -> dict:
    import tkinter as tk

    from PIL import ImageTk

    root = tk.Tk()
    root.title("ClearWayAI camera ROI")
    scale = min(960 / image.width, 600 / image.height, 10)
    w, h = round(image.width * scale), round(image.height * scale)
    photo = ImageTk.PhotoImage(image.resize((w, h)))
    prompt = tk.StringVar()
    tk.Label(root, textvariable=prompt).pack()
    canvas = tk.Canvas(root, width=w, height=h, highlightthickness=0)
    canvas.pack()
    canvas.create_image(0, 0, anchor="nw", image=photo)
    controls = tk.Frame(root)
    controls.pack()
    steps = ["road_surface", "stop_line", "downstream", "static_masks", "pose_boxes"]
    result: dict = {"static_masks": [], "pose_boxes": []}
    step = 0
    done = False
    points: list[tuple[int, int]] = []

    def label():
        prompt.set(
            f"{steps[step]} · Click vertices in order. For a pose box click opposite corners."
        )

    def click(event):
        x = min(image.width - 1, max(0, int(event.x * image.width / w)))
        y = min(image.height - 1, max(0, int(event.y * image.height / h)))
        points.append((x, y))
        canvas.create_oval(
            event.x - 2, event.y - 2, event.x + 2, event.y + 2, fill="orange", tags="draft"
        )
        if len(points) > 1:
            canvas.create_line(*display_points(points[-2:]), fill="orange", tags="draft")

    def display_points(vertices):
        return [
            xy
            for x, y in vertices
            for xy in ((x + 0.5) * w / image.width, (y + 0.5) * h / image.height)
        ]

    def clear():
        points.clear()
        canvas.delete("draft")

    def accept(repeat=False):
        nonlocal step, done
        key = steps[step]
        if repeat and key not in {"static_masks", "pose_boxes"}:
            return
        if key == "static_masks" and not points and not repeat:
            pass
        elif key == "pose_boxes":
            if len(points) != 2:
                prompt.set("Choose two opposite corners of a static, high-contrast feature.")
                return
            (x, y), (r, b) = points
            box = (min(x, r), min(y, b), max(x, r) + 1, max(y, b) + 1)
            if min(box[2] - box[0], box[3] - box[1]) < 4:
                prompt.set("Select a static landmark at least four pixels wide and high.")
                return
            result[key].append(box)
            canvas.create_rectangle(*display_points(points), outline="white")
            repeat = repeat or len(result[key]) < 2
        elif (key == "stop_line" and len(points) != 2) or (key != "stop_line" and len(points) < 3):
            prompt.set(
                f"{key} requires {'two endpoints' if key == 'stop_line' else 'at least three vertices'}."
            )
            return
        else:
            if key != "stop_line":
                try:
                    validate_polygon(points)
                except ValueError as exc:
                    prompt.set(str(exc))
                    return
                color = {"road_surface": "cyan", "downstream": "green", "static_masks": "magenta"}[
                    key
                ]
                canvas.create_polygon(*display_points(points), outline=color, fill="")
            else:
                if points[0] == points[1]:
                    prompt.set("Choose two distinct stop line endpoints.")
                    return
                canvas.create_line(*display_points(points), fill="yellow")
            if key == "static_masks":
                result[key].append(list(points))
            else:
                result[key] = list(points)
        clear()
        if not repeat:
            step += 1
        if step == len(steps):
            done = True
            root.destroy()
        else:
            label()

    canvas.bind("<Button-1>", click)
    tk.Button(controls, text="Clear current shape", command=clear).pack(side="left")
    tk.Button(controls, text="Add another mask / anchor", command=lambda: accept(True)).pack(
        side="left"
    )
    tk.Button(controls, text="Next / finish", command=accept).pack(side="left")
    label()
    root.mainloop()
    if not done:
        raise SystemExit("Annotation cancelled")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--frame", type=Path, help="Authorized local reference image, at native resolution"
    )
    source.add_argument(
        "--replay", action="store_true", help="Use the bundled T65 synthetic source"
    )
    parser.add_argument("--camera-id", required=True)
    parser.add_argument("--edge", required=True)
    parser.add_argument("--direction", choices=["EB", "WB", "NB", "SB"], required=True)
    parser.add_argument("--direction-evidence", required=True)
    parser.add_argument(
        "--source-reference", required=True, help="Non-sensitive reference ID or review record"
    )
    parser.add_argument("--version", required=True, type=int)
    parser.add_argument(
        "--annotations", type=Path, help="Existing pixel shapes and pose_boxes; omit to draw"
    )
    parser.add_argument(
        "--survey", type=Path, help="Optional measured control and independent check landmarks"
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.replay:
        from apps.api.src.camera_providers import CameraPolicy, LocalReplayProvider
        from data.scripts.audit_camera_sources import REGISTRY, LocalReplay, load_sources

        replay = load_sources().get(args.camera_id)
        if not isinstance(replay, LocalReplay):
            parser.error("Select a registered local replay camera")
        image = LocalReplayProvider(replay, REGISTRY.parent, CameraPolicy()).read(None).image
    else:
        with Image.open(args.frame) as reference:
            image = reference.convert("RGB")
    shapes = (
        json.loads(args.annotations.read_text(encoding="utf-8-sig"))
        if args.annotations
        else draw_regions(image)
    )
    boxes = shapes.pop("pose_boxes")
    for x, y, r, b in boxes:
        if not (0 <= x < r <= image.width and 0 <= y < b <= image.height):
            parser.error("Pose box outside reference image")
    profile = ROIProfile.model_validate(
        {
            "camera_id": args.camera_id,
            "roi_version": args.version,
            "reviewed_at": datetime.now(timezone.utc),
            "source_reference": args.source_reference,
            "mode": "DEMO_FIXTURE" if args.replay else "AUTHORIZED_READ_ONLY",
            "image_size": image.size,
            "edge_id": args.edge,
            "direction": args.direction,
            "direction_evidence": args.direction_evidence,
            "geometry": shapes,
            "anchors": [{"box": box, "signature": patch_signature(image, box)} for box in boxes],
            "survey": json.loads(args.survey.read_text(encoding="utf-8-sig"))
            if args.survey
            else None,
        }
    )
    if args.output.exists():
        old = json.loads(args.output.read_text(encoding="utf-8"))
        if old["camera_id"] != profile.camera_id or old["roi_version"] >= profile.roi_version:
            parser.error("Use a new file or a higher version for the same camera")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=args.output.parent, delete=False
    ) as tmp:
        tmp.write(profile.model_dump_json(indent=2) + "\n")
    try:
        os.replace(tmp.name, args.output)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    print(f"{profile.camera_id} ROI v{profile.roi_version} saved to {args.output}")


if __name__ == "__main__":
    main()
