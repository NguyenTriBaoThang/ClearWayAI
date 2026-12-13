"""Detection metrics with explicit support, one-to-one matches and missing denominators."""

from __future__ import annotations

from statistics import mean

from ai.detection.camera_perception import CLASSES
from ai.detection.metrics import compute_ap
from ai.detection.traffic_dataset import Box
from ai.detection.yolo_detector import Detection, compute_iou


def _ratio(numerator: int, denominator: int):
    return numerator / denominator if denominator else None


def _match(truth, ranked, threshold, same_class=True):
    used = set()
    hits = []
    for index, pred in ranked:
        candidates = (
            (compute_iou(pred.bbox, box.xyxy), j)
            for j, box in enumerate(truth[index])
            if (index, j) not in used and (not same_class or pred.class_name == box.label)
        )
        overlap, j = max(candidates, default=(0, -1))
        if overlap >= threshold:
            used.add((index, j))
            hits.append((index, j))
        else:
            hits.append(None)
    return hits


def _ap(matches, support):
    recalls, precisions = [], []
    tp = 0
    for rank, hit in enumerate(matches, 1):
        tp += int(hit is not None)
        recalls.append(tp / support)
        precisions.append(tp / rank)
    return compute_ap(recalls, precisions)


def score(truth: list[list[Box]], predictions: list[list[Detection]]) -> dict:
    """Inputs use pixel xyxy on the same crop. AP uses all detections above the model floor."""
    if len(truth) != len(predictions):
        raise ValueError("Ground truth and predictions must have equal frame counts")
    ranked = sorted(
        ((i, p) for i, frame in enumerate(predictions) for p in frame),
        key=lambda pair: pair[1].confidence,
        reverse=True,
    )
    operating = [item for item in ranked if item[1].confidence >= 0.25]
    classes = {}
    matched = set()
    for label in CLASSES:
        support = sum(box.label == label for frame in truth for box in frame)
        candidates = [(i, p) for i, p in ranked if p.class_name == label]
        count = sum(p.confidence >= 0.25 for _, p in candidates)
        hits = _match(truth, candidates, 0.5)
        matched.update(hit for hit in hits[:count] if hit is not None)
        tp = sum(hit is not None for hit in hits[:count])
        aps = (
            [_ap(_match(truth, candidates, t / 100), support) for t in range(50, 96, 5)]
            if support
            else []
        )
        classes[label] = {
            "support": support,
            "tp": tp,
            "fp": count - tp,
            "fn": support - tp,
            "precision": _ratio(tp, count),
            "recall": _ratio(tp, support),
            "ap50": aps[0] if aps else None,
            "ap50_95": mean(aps) if aps else None,
        }
    labels = (*CLASSES, "background")
    confusion = {name: dict.fromkeys(labels, 0) for name in labels}
    paired = _match(truth, operating, 0.5, same_class=False)
    for (_, pred), hit in zip(operating, paired, strict=True):
        actual = truth[hit[0]][hit[1]].label if hit else "background"
        confusion[actual][pred.class_name] += 1
    assigned = set(paired)
    occluded = []
    for i, frame in enumerate(truth):
        for j, box in enumerate(frame):
            if (i, j) not in assigned:
                confusion[box.label]["background"] += 1
            if box.label == "motorcycle" and box.occluded:
                occluded.append((i, j) in matched)
    supported = [v for v in classes.values() if v["support"]]
    return {
        "frames": len(truth),
        "classes": classes,
        "confusion_actual_by_predicted": confusion,
        "map50": mean(v["ap50"] for v in supported) if supported else None,
        "map50_95": mean(v["ap50_95"] for v in supported) if supported else None,
        "occluded_motorcycles": {
            "support": len(occluded),
            "misses": occluded.count(False) if occluded else None,
            "recall": _ratio(sum(occluded), len(occluded)),
        },
    }
