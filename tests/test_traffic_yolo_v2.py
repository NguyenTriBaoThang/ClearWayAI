"""T89 tests use temporary geometric test fixtures only. No training or network calls."""

import hashlib
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image, ImageDraw

from ai.detection import traffic_yolo as cli
from ai.detection.traffic_dataset import CLASSES, DEFAULT, ROOT, Box, audit, digest, prepare
from ai.detection.traffic_metrics import score
from ai.detection.yolo_detector import Detection


def fixture(base: Path, number: int):
    directory = base / "images"
    directory.mkdir(exist_ok=True)
    path = directory / f"sample{number}.png"
    img = Image.new("RGB", (32, 32))
    x = number * 8
    ImageDraw.Draw(img).rectangle((x, 0, x + 7, 31), fill="white")
    img.save(path)
    return {
        "id": path.stem,
        "camera_id": f"test-camera-{number}",
        "session_id": f"test-session-{number}",
        "source_mode": "LICENSED_PUBLIC",
        "captured_at": "2026-01-03T10:00:00Z",
        "license_ref": "unit-test-only",
        "training_allowed": True,
        "evaluation_allowed": True,
        "redaction_verified": True,
        "annotator": "test-a",
        "reviewer": "test-b",
        "parent_sha256": hashlib.sha256(str(number).encode()).hexdigest(),
        "sha256": digest(path),
        "roi": [0, 0, 32, 32],
        "lighting": "day",
        "rain": False,
        "boxes": [{"label": "motorcycle", "xyxy": [x, 0, x + 8, 32], "occluded": False}],
    }


@pytest.fixture
def draft(tmp_path):
    data = json.loads(DEFAULT.read_bytes())
    for i, split in enumerate(("train", "val", "test")):
        data["splits"][split].append(fixture(tmp_path, i))
    return data


def write(base, data):
    path = base / "manifest.json"
    path.write_text(json.dumps(data), encoding="utf8")
    return path


def test_audit_and_conversion(tmp_path, draft):
    path = write(tmp_path, draft)
    manifest, report = audit(path)
    assert report["training_status"] == "BLOCKED_EXTERNAL"
    assert report["splits"]["test"]["day"] == 1
    config = prepare(tmp_path, manifest, tmp_path / "work")
    assert (config.parent / "labels/train/sample0.txt").read_text() == "0 0.125 0.5 0.25 1.0"
    assert "motorcycle" in config.read_text()
    assert not (config.parent / "images/test").exists()


def test_field_requires_independent_grant_for_training_and_selection(tmp_path, draft):
    row = draft["splits"]["val"][0]
    row["source_mode"] = "AUTHORIZED_FIELD"
    path = write(tmp_path, draft)
    with pytest.raises(ValueError, match="field grant"):
        audit(path)
    grant = {
        "camera_id": row["camera_id"],
        "session_id": row["session_id"],
        "reference": row["license_ref"],
        "license": "unit-test-only",
        "uses": ["store_redacted", "annotate", "evaluate"],
    }
    ledger = tmp_path / "grants.json"
    ledger.write_text(json.dumps([grant]), encoding="utf8")
    with pytest.raises(ValueError, match="field grant"):
        audit(path, ledger)
    grant["uses"].append("train")
    ledger.write_text(json.dumps([grant]), encoding="utf8")
    assert audit(path, ledger)[1]["splits"]["val"]["frames"] == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"camera_id": "CAM_ITS_HCMC_0104"},
        {"camera_id": "CLEARWAY-ROAD-REPLAY"},
        {"redaction_verified": False},
        {"training_allowed": False},
        {"evaluation_allowed": False},
        {"reviewer": "test-a"},
        {"license_ref": " "},
        {"id": "../escape"},
        {"captured_at": "2026-05-12T12:00:00"},
        {"roi": [0, 0, 100, 32]},
        {"boxes": [{"label": "ambulance", "xyxy": [0, 0, 8, 8], "occluded": False}]},
        {"boxes": [{"label": "bus", "xyxy": [1, 0, 1, 8], "occluded": False}]},
        {"sha256": "1" * 64},
    ],
)
def test_disallowed_input(tmp_path, draft, changes):
    draft["splits"]["train"][0].update(changes)
    with pytest.raises(ValueError):
        audit(write(tmp_path, draft))


@pytest.mark.parametrize("key", ["camera_id", "session_id", "parent_sha256", "sha256"])
def test_group_leakage(tmp_path, draft, key):
    draft["splits"]["test"][0][key] = draft["splits"]["train"][0][key]
    with pytest.raises(ValueError, match="Split leakage"):
        audit(write(tmp_path, draft))


def test_pixel_and_near_duplicates(tmp_path, draft):
    path = tmp_path / "images/sample2.png"
    from PIL.PngImagePlugin import PngInfo

    metadata = PngInfo()
    metadata.add_text("fixture", "re-encoded")
    with Image.open(tmp_path / "images/sample0.png") as img:
        for reason in ("Duplicate pixels", "Near duplicate"):
            img.save(path, pnginfo=metadata)
            draft["splits"]["test"][0]["sha256"] = digest(path)
            with pytest.raises(ValueError, match=reason):
                audit(write(tmp_path, draft))
            img.putpixel((2, 2), (0, 0, 0))


def test_empty_holdout_keeps_null_and_training_stops_before_model_load(tmp_path, monkeypatch):
    manifest, report = audit()
    assert report["training_status"] == "BLOCKED_EXTERNAL"
    run = tmp_path / "run"
    monkeypatch.setattr(cli, "load", lambda *_: pytest.fail("Training was not authorized"))
    with pytest.raises(ValueError, match="BLOCKED_EXTERNAL"):
        cli.train(DEFAULT, manifest, report, run, "cpu", 3, 2, False)
    assert not run.exists()
    assert cli.measure(None, [], [], "cpu") is None
    assert score([], [])["map50"] is None


def test_resume_refuses_changed_inputs(tmp_path, draft, monkeypatch):
    path = write(tmp_path, draft)
    manifest, report = audit(path)
    # Exercise orchestration in isolation with an interrupted trainer stub.
    report["training_status"] = "ELIGIBLE"
    run = tmp_path / "run"
    model = Mock()
    model.train.side_effect = InterruptedError
    monkeypatch.setattr(cli, "checkpoint", lambda: path)
    monkeypatch.setattr(cli, "load", lambda _: model)
    with pytest.raises(InterruptedError):
        cli.train(path, manifest, report, run, "cpu", 3, 2, False)
    assert model.train.call_args.kwargs["seed"] == 89
    assert model.train.call_args.kwargs["save_period"] == 1
    with pytest.raises(ValueError, match="No local training checkpoint"):
        cli.train(path, manifest, report, run, "cpu", 3, 2, True)
    (run / "data/labels/train/sample0.txt").write_text("", encoding="utf8")
    with pytest.raises(ValueError, match="Cannot resume"):
        cli.train(path, manifest, report, run, "cpu", 3, 2, True)


def test_resume_and_candidate_are_bound_to_the_frozen_run(tmp_path, draft, monkeypatch):
    path = write(tmp_path, draft)
    manifest, report = audit(path)
    report["training_status"] = "ELIGIBLE"
    run = tmp_path / "run"
    weights = run / "detector/weights"
    model = Mock()
    model.train.side_effect = InterruptedError
    monkeypatch.setattr(cli, "checkpoint", lambda: path)
    loader = Mock(return_value=model)
    monkeypatch.setattr(cli, "load", loader)
    with pytest.raises(InterruptedError):
        cli.train(path, manifest, report, run, "cpu", 3, 2, False)
    weights.mkdir(parents=True)
    (weights / "last.pt").write_bytes(b"unit-test-only")
    best = weights / "best.pt"
    model.train.side_effect = lambda **kw: best.write_bytes(b"unit-test-only")
    cli.train(path, manifest, report, run, "cpu", 3, 2, True)
    loader.assert_called_with(weights / "last.pt")
    model.train.assert_called_with(resume=True, device="cpu")
    assert cli.candidate(run, report) == best
    with pytest.raises(ValueError, match="completed"):
        cli.train(path, manifest, report, run, "cpu", 3, 2, True)
    best.write_bytes(b"changed")
    with pytest.raises(ValueError, match="do not match"):
        cli.candidate(run, report)


def test_precision_ap_confusion_and_occlusion_use_real_denominators():
    a, b = (0, 0, 10, 10), (20, 0, 30, 10)
    truth = [
        [Box(label="motorcycle", xyxy=a, occluded=True), Box(label="bus", xyxy=b, occluded=False)]
    ]
    predictions = [
        [Detection(a, 0.95, 1, "car"), Detection(b, 0.90, 2, "bus"), Detection(b, 0.85, 2, "bus")]
    ]
    metrics = score(truth, predictions)
    assert metrics["classes"]["truck"]["ap50"] is None
    assert metrics["classes"]["bus"]["precision"] == 0.5
    assert metrics["classes"]["motorcycle"]["recall"] == 0
    assert metrics["confusion_actual_by_predicted"]["motorcycle"]["car"] == 1
    assert metrics["confusion_actual_by_predicted"]["background"]["bus"] == 1
    assert metrics["occluded_motorcycles"] == {"support": 1, "misses": 1, "recall": 0}
    assert metrics["map50_95"] == 0.5
    with pytest.raises(ValueError, match="equal frame"):
        score(truth, [])


def test_recorded_baseline_is_separate_from_training_and_held_out_metrics():
    folder = ROOT / "docs/v2/task-reports"
    baseline = json.loads((folder / "T89-baseline.json").read_bytes())
    exported = json.loads((folder / "T89-export.json").read_bytes())["export"]
    evaluation = baseline["evaluation"]
    assert baseline["review"]["manifest_sha256"] == digest(DEFAULT)
    assert evaluation["held_out"] == {"pretrained": None, "fine_tuned": None}
    ref = evaluation["diagnostic_only"]
    assert ref["purpose"] == "DIAGNOSTIC_ONLY" and ref["pretrained"]["frames"] == 1
    assert list(ref["pretrained"]["classes"]) == list(CLASSES)
    assert ref["pretrained"]["occluded_motorcycles"]["recall"] is None
    assert evaluation["sha256"] == exported["source_sha256"]
    assert exported["source_model"] == "yolo11s-coco"
    assert len(exported["sha256"]) == 64 and exported["size_bytes"] > 0
