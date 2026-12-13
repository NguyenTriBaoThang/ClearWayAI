"""T90 cross-split evaluation and missing-data behavior."""

import json

import pytest

from ai.state import congestion_comparison as comparison
from ai.state.camera_congestion import STATES


def test_validation_selection_is_independent_of_test_targets():
    rows = comparison.stress_rows()
    first = comparison.compare(rows)
    assert first["status"] == "COMPARED"
    assert set(first["test"]) == {"hysteresis", "logistic", "random_forest"}
    assert first["test"]["hysteresis"]["top_label_ece"] is None
    assert 0 <= first["test"]["logistic"]["top_label_ece"] <= 1
    assert all(first["splits"]["test"]["support"][state] for state in STATES)
    for row in rows:
        if row["split"] == "test":
            row.update(state="UNKNOWN", count=None, occupancy=None)
    second = comparison.compare(rows)
    assert first["selected_on_validation"] == second["selected_on_validation"]
    for result in second["test"].values():
        assert result["confusion_matrix"] is None
        assert result["count_mae"] is None and result["top_label_ece"] is None
        assert result["false_alert_rate"] is result["critical_recall"] is None


def test_unknown_predictions_count_as_misses_and_ece_uses_probabilities_only():
    row = comparison.stress_rows()[0]
    rows = [
        dict(row, state="FREE", prediction="CRITICAL", probability=0.8),
        dict(row, state="CRITICAL", prediction="CRITICAL", probability=0.8),
        dict(row, state="CRITICAL", prediction="UNKNOWN", probability=None),
    ]
    result = comparison.metrics(rows)
    assert result["critical_recall"] == 0.5 and result["false_alert_rate"] == 1
    assert result["confusion_matrix"]["CRITICAL"]["UNKNOWN"] == 1
    assert result["top_label_ece"] == pytest.approx(0.3)
    assert result["probability_samples"] == 2
    assert comparison.features(rows[-1]) is None


@pytest.mark.parametrize("key", ["camera_id", "session_id"])
def test_comparison_rejects_leakage_and_mixed_modes(key):
    a, b = comparison.stress_rows()[::150]
    with pytest.raises(ValueError, match="leakage"):
        comparison.compare([a, dict(b, **{key: a[key].upper()})])
    with pytest.raises(ValueError, match="mix"):
        comparison.compare([a, dict(b, mode="HCMC_FIELD")])


def test_frozen_review_never_trains_on_held_out_replay():
    pilot = comparison.pilot
    evidence = json.loads((pilot.ROOT / "docs/v2/task-reports/T90-comparison.json").read_bytes())
    assert evidence["scripted"]["design_sha256"] == pilot.text_digest(comparison.LAYOUTS)
    reviewed = evidence["reviewed"]
    assert reviewed["manifest_sha256"] == pilot.text_digest(pilot.MANIFEST)
    assert reviewed["mode"] == "DEMO_FIXTURE"
    report = reviewed["comparison"]
    assert report["training_rows"] == 0 and report["selected_on_validation"] is None
    assert list(report["test"]) == ["hysteresis"]
    measurements = report["test"]["hysteresis"]
    assert measurements["critical_recall"] is None
    assert measurements["confusion_matrix"]["FREE"]["UNKNOWN"] == 3
    assert measurements["count_mae"] == 1
    assert measurements["state_coverage"] == 0
    assert measurements["occupancy_mae"] == pytest.approx(32 / 888)
    assert all(row["switch_margin"] is None for row in reviewed["test_observations"])
