"""T104 tests. Apart from the final integration case all inputs are frozen SUMO rollouts."""

import copy
import json
import shutil

import gymnasium as gym
import numpy as np
import pytest
from gymnasium.utils.env_checker import check_env

from ai.rl.ppo_agent import PPOAgent
from ai.rl.sumo_env import FEATURES, SumoEnv, cost, shield
from ai.rl.train_sumo import ARTIFACTS, CONFIG, compare, load, restore, train
from controller.scheduler.joint_drain_gate import UnsafeProgram
from simulation.experiments.ppo_rollouts import OUTPUT, Case, collect


@pytest.fixture
def data():
    return load(OUTPUT)


def test_gym_and_disjoint_sumo_splits(data):
    _, splits = data
    check_env(SumoEnv(splits["train"]), skip_render_check=True)
    rows = sum(splits.values(), [])
    assert [len(splits[s]) for s in ("train", "validation", "test")] == [8, 3, 8]
    assert len({r["seed"] for r in rows}) == len(rows)
    for field in ("cross", "distance", "demand_sha256"):
        assert {r[field] for r in splits["test"]}.isdisjoint(
            r[field] for r in splits["train"] + splits["validation"]
        )
    training = {r["network_sha256"] for r in splits["train"]}
    assert training.isdisjoint(
        r["network_sha256"] for r in splits["test"] if r["topology"] == "restricted"
    )
    for r in rows:
        for path, node in r["nodes"].items():
            if "metrics" in node:
                assert node["completed"] == 8 + r["cross"] + (
                    0 if r["profile"] == "clear_exit" else 24
                )
                assert cost(node["metrics"]) > 0
            else:
                mask, _ = shield(node["review"])
                assert mask[node["joint"]]
                assert np.flatnonzero(mask).tolist() == [
                    i for i in range(4) if path + str(i) in r["nodes"]
                ]


@pytest.mark.parametrize(
    "change",
    [
        {"observed_at": 0},
        {"pedestrian_clear": False},
        {"priority_clear": False},
        {"receiving_free_m": 0},
        {"side_oldest_s": 61},
        {"side_queue_upper": 999},
    ],
)
def test_all_actions_rechecked_on_step(data, change):
    _, splits = data
    env = SumoEnv(splits["train"])
    _, info = env.reset(options={"index": 0})
    assert info["action_mask"][1]
    env.node["review"]["observation"].update(change)
    _, reward, done, _, result = env.step(1)
    assert done and result["requested"] == 1 and result["applied"] == 0 and result["veto"]
    assert reward == -10
    with pytest.raises(gym.error.ResetNeeded):
        env.step(0)


def test_no_partial_search_or_unreviewed_fallback(data):
    env = SumoEnv(data[1]["train"])
    env.reset(options={"index": 0})
    review = env.node["review"]
    assert env.action_masks()[1]
    altered = copy.deepcopy(review)
    altered["reason"] = "TIMEOUT"
    assert shield(altered)[0].tolist() == [True, False, False, False]
    for candidate in review["candidates"]:
        candidate["forecast"].pop("early_platoon", None)
    assert not env.action_masks()[1]
    review["observation"]["nominal_reviewed"] = False
    with pytest.raises(UnsafeProgram):
        env.step(0)


def test_masked_policy_and_optimizer_only_update_eligible_logits():
    agent = PPOAgent(CONFIG, seed=104)
    mask = np.array([True, True, False, False])
    obs = np.ones(len(FEATURES), dtype=np.float32)
    with pytest.raises(ValueError):
        agent.policy.select_action(obs, mask=~np.ones(4, dtype=bool))
    with pytest.raises(ValueError):
        agent.store_transition(obs, 2, 0, 0, 0, True, mask)
    probs = agent.policy.forward_actor(obs, mask)[0]
    assert probs[2:].sum() == 0
    for action in range(2):
        agent.store_transition(
            obs, action, float(action), 0, float(np.log(probs[action])), True, mask
        )
    before = agent.policy.params["w_a3"].copy()
    agent.update(0)
    np.testing.assert_array_equal(before[:, 2:], agent.policy.params["w_a3"][:, 2:])
    assert agent.policy.forward_actor(obs, mask)[0][1] > probs[1]


def test_resume_restores_adam_rng_and_training_history(data, tmp_path):
    digest, splits = data
    a, b = tmp_path / "all.json", tmp_path / "resume.json"
    args = (digest, splits["train"], splits["validation"])
    train(a, 104, 5, *args)
    train(b, 104, 2, *args)
    train(b, 104, 5, *args, resume=True)
    assert a.read_bytes() == b.read_bytes()
    with pytest.raises(ValueError):
        restore(a, 105, digest)
    with pytest.raises(ValueError):
        restore(a, 104, "other")


def test_failed_cases_are_not_dropped(tmp_path):
    raw = json.loads(OUTPUT.read_bytes())
    raw["cases"][-1]["status"] = "FAILED"
    path = tmp_path / "failed.json"
    path.write_text(json.dumps(raw))
    with pytest.raises(ValueError):
        load(path)


def test_frozen_weights_reproduce_held_out_comparison(data):
    digest, splits = data
    report = compare(ARTIFACTS, [104, 204, 304], digest, splits)
    assert report == json.loads((ARTIFACTS / "evaluation.json").read_bytes())
    assert report["recommended"] == "joint"
    assert not report["failed_episodes"]
    for policy, runs in report["runs"].items():
        assert [r["seed"] for r in runs] == [r["seed"] for r in splits["test"]]
        assert all(s["applied"] in s["allowed"] for r in runs for s in r["steps"])
        if policy.startswith("ppo"):
            assert report["summaries"][policy]["vetoes"] == 0


@pytest.mark.skipif(not shutil.which("sumo") or not shutil.which("netconvert"), reason="Needs SUMO")
def test_real_sumo_held_out_topology():
    case = collect(Case("test", 10607, "busy_exit", 5, 78, "restricted"))
    assert case["status"] == "OK"
    env = SumoEnv([case])
    env.reset(seed=5)
    _, reward, done, _, info = env.step(0)
    assert done and reward == 0 and info["completed"] == 37
