"""T91 paired splits, horizon semantics and numerical replay."""

import json
import shutil

import numpy as np
import pytest

from ai.clearance import plan_models as models
from simulation.experiments import plan_clearance as sim


@pytest.fixture
def data():
    return json.loads(sim.DATA.read_bytes())


def test_storage_and_queue_are_both_required():
    ok = {"stopped": 2, "storage": 0.85, "downstream_storage": 0.2}
    assert sim.ready(2, ok)
    assert not sim.ready(3, ok)
    for key, value in (("stopped", 3), ("storage", 0.84), ("downstream_storage", 0.19)):
        assert not sim.ready(2, {**ok, key: value})


def test_no_future_labels_or_arrivals_in_features(data):
    s = data["scenarios"][0]
    plan = s["plans"][0]
    x = models.encode(s["history"], plan)
    assert x.shape == (5, len(models.FEATURES))
    assert len({models.encode(s["history"], p).tobytes() for p in s["plans"]}) == 4
    plan["outcome"] = {"clearance_s": 999}
    s["demand"]["arrivals"] = 999
    np.testing.assert_array_equal(x, models.encode(s["history"], plan))
    s["history"][-1]["t"] = sim.DECISION
    with pytest.raises(ValueError, match="pre-decision"):
        models.encode(s["history"], plan)


@pytest.mark.parametrize("key", ["scenario", "seed", "demand_sha256", "drain_node", "links"])
def test_split_leakage_is_rejected(data, key):
    data["scenarios"][-1][key] = data["scenarios"][0][key]
    with pytest.raises(ValueError, match="leaked|topology"):
        models.split_rows(data)


def test_censored_is_missing_not_zero(data):
    groups = models.split_rows(data)
    assert [sum(y is None for _, _, y in rows) for rows in groups.values()] == [3, 1, 0]
    censor = next(
        p["outcome"]
        for s in data["scenarios"]
        for p in s["plans"]
        if p["outcome"]["status"] == "CENSORED"
    )
    assert censor["clearance_s"] is None and censor["observed_s"] == sim.HORIZON
    censor["clearance_s"] = 0
    with pytest.raises(ValueError, match="censored"):
        models.split_rows(data)


def test_registered_evidence_and_training_normalization(data):
    registry = json.loads((models.OUTPUT / "registry.json").read_bytes())
    report = json.loads((models.OUTPUT / "evaluation.json").read_bytes())
    assert registry["scope"] == "OFFLINE_ONLY"
    assert models.digest(sim.DATA) == registry["dataset_sha256"] == report["dataset_sha256"]
    assert registry["evaluation_sha256"] == models.digest(models.OUTPUT / "evaluation.json")
    for name in models.FILES:
        assert registry["artifacts"][name] == models.digest(models.OUTPUT / name)
    groups = models.split_rows(data)
    x = np.stack([x for _, x, y in groups["train"] if y is not None])
    scaler = json.loads((models.OUTPUT / "scaler.json").read_bytes())
    np.testing.assert_allclose(scaler["mean"], x.mean(axis=(0, 1)), rtol=1e-5)
    assert registry["selected_on_val_mae"] == min(
        report["val"], key=lambda k: report["val"][k]["mae_s"]
    )
    for split in ("val", "test"):
        for result in report[split].values():
            errors = []
            for (seed, _, target), row in zip(groups[split], result["residuals"], strict=True):
                assert row["seed"] == seed and row["observed_s"] == target
                if target is None:
                    assert row["residual_s"] is None
                else:
                    assert row["residual_s"] == pytest.approx(target - row["prediction_s"])
                    errors.append(row["residual_s"])
            assert result["mae_s"] == pytest.approx(np.mean(np.abs(errors)))
            assert result["rmse_s"] == pytest.approx(np.sqrt(np.mean(np.square(errors))))
            assert result["p95_ms"] >= result["p50_ms"] >= 0


def test_hash_guard_rejects_changed_checkpoint(tmp_path):
    for filename in (*models.FILES, "registry.json"):
        shutil.copy(models.OUTPUT / filename, tmp_path / filename)
    (tmp_path / "gru.npz").write_bytes(b"invalid")
    with pytest.raises(ValueError, match="checksum"):
        models.load_bundle(tmp_path)


def test_retrain_and_reload_checkpoints(tmp_path, data):
    pytest.importorskip("xgboost")
    registry = models.train(sim.DATA, tmp_path)
    reference = json.loads((models.OUTPUT / "evaluation.json").read_bytes())
    assert registry["selected_on_val_mae"] == reference["selected_on_val_mae"]
    rows = models.split_rows(data)["test"]
    for name, fn in models.predictors(models.load_bundle(tmp_path)).items():
        np.testing.assert_allclose(
            [fn(x) for _, x, _ in rows],
            [r["prediction_s"] for r in reference["test"][name]["residuals"]],
            atol=1e-4,
        )


def test_real_sumo_plan_pair(data):
    if not shutil.which("sumo") or not shutil.which("netconvert"):
        pytest.skip("SUMO and netconvert required")
    trial = sim.collect(splits={"train": [91001]})
    actual = trial["scenarios"][0]
    assert len(actual["plans"]) == 4
    assert actual["history"][-1]["t"] < sim.DECISION
    assert actual["drain_node"] == data["scenarios"][0]["drain_node"]
    assert all(p["outcome"]["status"] in ("CLEARED", "CENSORED") for p in actual["plans"])
