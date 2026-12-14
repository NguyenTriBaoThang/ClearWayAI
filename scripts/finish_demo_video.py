"""Encode the last five minutes of an offline Playwright presentation, with a short end hold."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / ".clearway/t107"
EVIDENCE = ROOT / "docs/v2/task-reports/T107"
SECONDS = 300
FPS = 15


def export(ffmpeg: str):
    import cv2

    run = json.loads((CAPTURE / "capture.json").read_text(encoding="utf8"))
    samples = run["samples"]
    if (
        run["errors"]
        or run["speed"] != 1
        or len(samples) != 15
        or samples[0]["elapsed"] != "00:00 / 05:00"
        or samples[-1]["elapsed"] != "05:00 / 05:00"
        or any(s["left"] != s["right"] or s["signals"][:4].upper() != s["led"] for s in samples)
    ):
        raise ValueError("Incomplete or unsynchronized presentation")
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    source = CAPTURE / "capture.webm"
    output = CAPTURE / "demo.mp4"
    # The browser keeps recording for 2.5 s after the final chapter. Cut away
    # navigation and retain the start at 00:00 and a brief final hold at 05:00.
    stream = cv2.VideoCapture(str(source))
    try:
        duration = stream.get(cv2.CAP_PROP_FRAME_COUNT) / stream.get(cv2.CAP_PROP_FPS)
    finally:
        stream.release()
    start = round(duration - SECONDS - 2.15, 3)
    if start < 0 or abs(start - run["offset"]) > 4:
        raise ValueError(f"Unexpected duration {duration}, player offset {run['offset']}")
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-y",
            "-ss",
            str(start),
            "-i",
            str(source),
            "-t",
            str(SECONDS),
            "-an",
            "-vf",
            f"fps={FPS}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-threads",
            "3",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(output),
        ],
        check=True,
    )
    clip = cv2.VideoCapture(str(output))
    try:
        if clip.get(cv2.CAP_PROP_FPS) != FPS or clip.get(cv2.CAP_PROP_FRAME_COUNT) != FPS * SECONDS:
            raise ValueError("Unexpected duration")
        for frame in (0, 135 * FPS, FPS * SECONDS - 1):
            clip.set(cv2.CAP_PROP_POS_FRAMES, frame)
            ok, image = clip.read()
            if not ok or image.shape[:2] != (900, 1600) or image.std() < 10:
                raise ValueError(f"Invalid frame {frame}")
            cv2.imwrite(str(CAPTURE / f"review-{frame}.png"), image)
    finally:
        clip.release()
    payload = output.read_bytes()
    run.update(
        seconds=SECONDS,
        fps=FPS,
        frames=FPS * SECONDS,
        source_seconds=duration,
        trim_start=start,
        bytes=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
    )
    (EVIDENCE / "demo.mp4").write_bytes(payload)
    (EVIDENCE / "capture.json").write_text(
        json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print(run["sha256"], len(payload), "bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    export(parser.parse_args().ffmpeg)
