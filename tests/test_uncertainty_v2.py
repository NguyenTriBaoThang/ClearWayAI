"""T92 independent calibration, censored outcomes, scheduler and API contracts."""

import json
import shutil

import pytest
from fastapi.testclient import TestClient

from ai.clearance import calibrate_plan as fit
from ai.clearance import uncertainty as gate
from apps.api.src.main import app
from controller.scheduler.uncertainty import PlanWindow, advisory, deadline_window

PATH = "/api/v2/dispatch/clearance-window"
BODY = {
    "source": "SUMO",
    "link": gate.LINK,
    "as_of_s": 8,
    "eta_lower_s": 25,
    "eta_upper_s": 35,
    "buffer_s": 3,
    "coverage_pct": 90,
    "gate_hold_s": 24,
    "drain_green_s": 34,
    "replay_seed": 92031,
}


@pytest.fixture
def dataset():
    return json.loads(gate.EPISODES.read_bytes())


def _assert_close_nested(actual, expected):
    if isinstance(expected, dict):
        assert actual.keys() == expected.keys()
        for key in expected:
            _assert_close_nested(actual[key], expected[key])
    elif isinstance(expected, float):
        assert actual == pytest.approx(expected, rel=1e-12, abs=1e-12)
    else:
        assert actual == expected


def test_calibration_reproducible_and_evaluation_independent(dataset):
    old = json.loads(gate.pm.DATA.read_bytes())
    frozen = json.loads((gate.FOLDER / "calibration.json").read_bytes())
    assert fit.calibrate(old, dataset) == frozen
    assert set(frozen["calibration_seeds"]).isdisjoint(fit.TEST)
    report = json.loads((gate.FOLDER / "evaluation.json").read_bytes())
    assert report["episodes_sha256"] == gate.pm.digest(gate.EPISODES)
    assert report["calibration_sha256"] == gate.pm.digest(gate.FOLDER / "calibration.json")
    _assert_close_nested(fit.evaluate(dataset, 90), report["by_target"]["90"])
    y = dataset["scenarios"][-1]["plans"][-1]["outcome"]
    y["observed_s"] = y["clearance_s"] = 19.5
    assert fit.calibrate(old, dataset) == frozen
    dataset["scenarios"][-1]["seed"] = fit.CAL.start
    with pytest.raises(ValueError, match="leakage"):
        fit.calibrate(old, dataset)


def test_censoring_adds_infinite_scores_and_misses():
    scores = [float(i) for i in range(1, 20)] + [None]
    assert [gate.quantile(scores, level) for level in gate.LEVELS] == [17, 19, None]
    assert gate.quantile([], 90) is None
    stats = fit.metrics([{"actual_s": None, "lower_s": 3, "point_s": 6, "upper_s": 9}])
    assert stats["coverage"] == 0 and stats["upper_miss_rate"] == 1 and stats["mae_s"] is None
    assert fit.metrics([])["coverage"] is None


def test_monotone_intervals_and_conservative_signed_trigger():
    def run(**changes):
        return advisory(PlanWindow.model_validate(BODY | changes))

    low, mid, high = [run(coverage_pct=lvl) for lvl in gate.LEVELS]
    a, b, c = [res["clearance"] for res in (low, mid, high)]
    assert (
        0
        <= c["lower_s"]
        <= b["lower_s"]
        <= a["lower_s"]
        <= b["point_s"]
        <= a["upper_s"]
        <= b["upper_s"]
        <= c["upper_s"]
    )
    assert high["trigger_in_s"] <= mid["trigger_in_s"] <= low["trigger_in_s"]
    assert mid["trigger_in_s"] == pytest.approx(25 - b["upper_s"] - 3)
    assert mid["latest_estimate_s"] == pytest.approx(35 - b["lower_s"] - 3)
    assert mid["deadline_s"] == pytest.approx(8 + mid["trigger_in_s"])
    assert run(eta_lower_s=5)["decision"] == "DUE"
    assert run(eta_lower_s=5)["trigger_in_s"] < 0
    assert deadline_window(10, 15, {"upper_s": None}, 1, 1)["trigger_in_s"] is None
    assert deadline_window(10, 15, {"upper_s": 4, "lower_s": 5}, 1, 1)["trigger_in_s"] is None


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"link": "unknown"}, "UNSUPPORTED_MOVEMENT"),
        ({"as_of_s": 9}, "STALE_OR_FUTURE"),
        ({"as_of_s": 7}, "STALE_OR_FUTURE"),
        ({"replay_seed": None}, "MISSING_HISTORY"),
        ({"replay_seed": 92036}, "OUT_OF_DOMAIN"),
        ({"gate_hold_s": 0, "drain_green_s": 16}, "CENSORED_PLAN"),
    ],
)
def test_gated_samples_never_call_model(monkeypatch, change, reason):
    monkeypatch.setattr(gate, "point", lambda *_: pytest.fail("Gate did not abstain"))
    out = advisory(PlanWindow.model_validate(BODY | change))
    assert out["clearance"]["reason"] == reason
    assert out["decision"] == "UNKNOWN"
    assert out["deadline_s"] is out["trigger_in_s"] is out["clearance"]["confidence"] is None


def test_schema_fingerprint_and_missing_inputs(dataset, monkeypatch, tmp_path):
    history = dataset["scenarios"][30]["history"]
    payload = BODY | {"replay_seed": None, "history": history, "drain_delay_s": 0}

    def check(**kwargs):
        return advisory(PlanWindow.model_validate(payload | kwargs))["clearance"]["reason"]

    assert check() == "PLAN_CONFORMAL"
    assert check(drain_delay_s=None) == "MISSING_PHASE"
    history[-1]["future_count"] = 8
    assert check() == "SCHEMA_MISMATCH"
    history[-1].pop("future_count")
    history[-1]["storage"] = None
    assert check() == "MISSING_FEATURE"
    for name in ("schema.json", "registry.json", "discharge.json"):
        shutil.copy(gate.pm.OUTPUT / name, tmp_path / name)
    shutil.copytree(gate.FOLDER, tmp_path / "uncertainty")
    (tmp_path / "schema.json").write_text("{}", encoding="utf8")
    load = gate.load
    monkeypatch.setattr(gate, "load", lambda: load(tmp_path))
    monkeypatch.setattr(gate, "point", lambda *_: pytest.fail("Bad schema reached model"))
    assert (
        advisory(PlanWindow.model_validate(BODY))["clearance"]["reason"]
        == "CALIBRATION_UNAVAILABLE"
    )


def test_api_reports_explanation_without_claiming_clearance_probability():
    with TestClient(app) as client:
        response = client.post(PATH, json=BODY)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        result = response.json()
        assert result["real_actuator_permitted"] is False and result["mode"] == "SIMULATION"
        assert result["eta"]["basis"] == "SCENARIO_INPUT"
        pred = result["clearance"]
        assert pred["confidence"]["kind"] == "MARGINAL_COVERAGE_TARGET"
        assert pred["confidence"]["level"] == 0.9
        explanation = pred["explanation"]
        assert sum(
            explanation[k]
            for k in ("startup_s", "car_service_s", "motorcycle_service_s", "phase_delay_s")
        ) == pytest.approx(pred["point_s"])
        assert client.post(PATH, json=BODY | {"eta_upper_s": 5}).status_code == 422
        assert client.post(PATH, json=BODY | {"source": "CAMERA"}).status_code == 422
        assert client.post(PATH, json=BODY | {"history": []}).status_code == 422
        assert client.post(PATH, json=BODY | {"replay_seed": 92001}).status_code == 422
