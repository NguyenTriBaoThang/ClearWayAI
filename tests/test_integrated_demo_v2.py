"""T107 data binding and virtual LED regression. No transport or detector download."""

import hashlib
import json

import pytest

from simulation.experiments import export_integrated_demo as integrated
from simulation.experiments import export_operator_demo as demo


def pair():
    recording = demo.OUTPUT.read_text(encoding="utf8").strip()
    overlay = integrated.OUTPUT.read_text(encoding="utf8").strip()
    data = json.loads(recording.removeprefix(demo.PREFIX).removesuffix(";"))
    extra = json.loads(overlay.removeprefix(integrated.PREFIX).removesuffix(";"))
    assert hashlib.sha256(recording.encode()).hexdigest() == extra["recording_sha256"]
    for key in ("mode", "seed", "recorded", "demand"):
        assert extra[key] == data[key]
    return data, extra


def test_demo_graph_and_camera_provenance():
    data, extra = pair()
    assert extra["legs"] == integrated.graph_legs(data["route"])
    assert len(extra["legs"]) == 2 and all(leg["eta_s"] > 0 for leg in extra["legs"])
    camera = extra["camera"]
    manifest = json.loads((demo.bench.ROOT / "models/weights_manifest.json").read_bytes())
    assert camera["sha256"] == manifest["camera_detectors"][camera["model"]]["sha256"]
    assert camera["source"] == "YOLO_INFERENCE"
    assert len(camera["frames"]) == len(data["camera"]["frames"]) == 12
    # The three positive labels in this clip are human observations only.
    for label in data["camera"]["samples"]:
        assert label["count"] == 1
        assert camera["frames"][label["frame"]] == []


def test_led_replay_ack_mapping_and_watchdog():
    data, extra = pair()
    frames = data["runs"]["B4"]["frames"]
    actual = integrated.led_replay(frames)
    assert actual == extra["led"]
    assert actual["ids"] == ["node_a", "node_b", "node_c", "node_d"]
    assert actual["mode"] == "EMULATOR"
    assert actual["timeout"] == "AUTONOMOUS_FALLBACK"
    assert actual["frames"] == [frame[0][:4].upper() for frame in frames]
    tick = int((54.5 - data["start"]) / data["step"])
    assert data["runs"]["B2"]["frames"][tick][0][1] == "y"
    assert actual["frames"][tick][1] == "G"


def test_demo_rejects_unknown_phase_or_camera_source():
    with pytest.raises(ValueError, match="Unknown SUMO phase"):
        integrated.led_replay([["G?rGr"]])
    with pytest.raises(ValueError, match="synthetic camera"):
        integrated.camera_replay({"mode": "LIVE"})
    data, _ = pair()
    data["route"]["edges"][0] = []
    with pytest.raises(ValueError, match="Route mismatch"):
        integrated.graph_legs(data["route"])


def test_offline_capture_matches_recorded_ticks_and_media():
    data, extra = pair()
    folder = demo.bench.ROOT / "docs/v2/task-reports/T107"
    evidence = json.loads((folder / "capture.json").read_bytes())
    assert not evidence["errors"]
    assert evidence["seconds"] == 300
    assert evidence["frames"] == evidence["fps"] * 300
    assert len(evidence["samples"]) == 15
    for sample in evidence["samples"]:
        assert sample["left"] == sample["right"]
        tick = int(sample["right"])
        assert sample["signals"] == data["runs"]["B4"]["frames"][tick][0]
        assert sample["led"] == extra["led"]["frames"][tick]
    media = (folder / "demo.mp4").read_bytes()
    if media.startswith(b"version https://git-lfs.github.com/spec/v1"):
        # CI can verify the committed LFS object identity without pulling the movie.
        lines = media.decode("ascii").splitlines()
        assert "oid sha256:" + evidence["sha256"] in lines
        assert "size " + str(evidence["bytes"]) in lines
    else:
        assert media[4:8] == b"ftyp"
        assert len(media) == evidence["bytes"]
        assert hashlib.sha256(media).hexdigest() == evidence["sha256"]
