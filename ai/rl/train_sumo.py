"""Reproducible masked PPO on T104 SUMO branches. No online or field training."""

import argparse
import hashlib
import json
import statistics
from dataclasses import asdict
from pathlib import Path

import numpy as np

from ai.rl.ppo_agent import PPOAgent, PPOConfig
from ai.rl.sumo_env import FEATURES, SumoEnv
from simulation.experiments.ppo_rollouts import ACTIONS, OUTPUT, cases

ARTIFACTS = Path(__file__).resolve().parents[2] / "models/rl/t104"
CONFIG = PPOConfig(
    obs_dim=len(FEATURES),
    action_dim=len(ACTIONS),
    hidden_dim=16,
    sub_hidden_dim=8,
    gamma=1,
    gae_lambda=1,
    learning_rate=0.004,
    batch_size=16,
)
BASELINES = ("fixed", "reactive", "v1", "joint")
EPISODES_PER_UPDATE = 16


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, sort_keys=True, allow_nan=False) + "\n", encoding="utf8", newline="\n"
    )
    temp.replace(path)


def load(path):
    raw = path.read_bytes()
    data = json.loads(raw)
    rows = data["cases"]
    if data["mode"] != "ISOLATED_SUMO" or len(rows) != len(list(cases())):
        raise ValueError("Expected a complete isolated SUMO experiment")
    for row, spec in zip(rows, cases(), strict=True):
        if row["status"] != "OK" or any(row[k] != v for k, v in asdict(spec).items()):
            raise ValueError("Incomplete or mismatched SUMO split")
    return hashlib.sha256(raw).hexdigest(), {
        split: [r for r in rows if r["split"] == split] for split in ("train", "validation", "test")
    }


def episode(env, index, policy, agent=None, *, train=False, stale=False):
    obs, info = env.reset(options={"index": index, "stale": stale})
    steps = []
    total = 0.0
    while True:
        mask = info["action_mask"]
        if policy == "ppo":
            action, logp, value = agent.policy.select_action(
                obs, deterministic=not train, mask=mask
            )
        else:
            action = 0 if policy == "fixed" else env.node[policy]
        next_obs, reward, done, _, info = env.step(action)
        if train:
            agent.store_transition(obs, action, reward, value, logp, done, mask)
        total += reward
        steps.append({k: info[k] for k in ("requested", "allowed", "applied", "veto")})
        obs = next_obs
        if done:
            return {
                "seed": env.case["seed"],
                "stale": stale,
                "policy": policy,
                "steps": steps,
                "path": env.path,
                "reward": total,
                **env.node,
            }


def evaluate(rows, policy, agent=None):
    env = SumoEnv(rows)
    return [episode(env, i, policy, agent) for i in range(len(rows))]


def summary(runs):
    values = {}
    for name in runs[0]["metrics"]:
        series = [r["metrics"][name] for r in runs]
        values[name] = {"mean": statistics.mean(series), "variance": statistics.variance(series)}
    return {
        "episodes": len(runs),
        "vetoes": sum(s["veto"] is not None for r in runs for s in r["steps"]),
        "metrics": values,
    }


def checkpoint(agent, seed, digest, history):
    def arrays(tensors):
        return {k: v.tolist() for k, v in tensors.items()}

    return {
        "schema": 1,
        "seed": seed,
        "rollouts_sha256": digest,
        "config": asdict(agent.config),
        "history": history,
        "params": arrays(agent.policy.params),
        "rng": agent.policy._rng.bit_generator.state,
        "adam": {
            "t": agent.optimizer.t,
            "m": arrays(agent.optimizer.m),
            "v": arrays(agent.optimizer.v),
        },
    }


def restore(path, seed, digest):
    data = json.loads(path.read_bytes())
    if (data["schema"], data["seed"], data["rollouts_sha256"], data["config"]) != (
        1,
        seed,
        digest,
        asdict(CONFIG),
    ):
        raise ValueError("Checkpoint does not match seed, config or SUMO data")
    agent = PPOAgent(CONFIG, seed)
    agent.policy._rng.bit_generator.state = data["rng"]
    agent.optimizer.t = data["adam"]["t"]
    for target, source in (
        (agent.policy.params, data["params"]),
        (agent.optimizer.m, data["adam"]["m"]),
        (agent.optimizer.v, data["adam"]["v"]),
    ):
        for k, v in target.items():
            arr = np.asarray(source[k], dtype=v.dtype)
            if arr.shape != v.shape or not np.isfinite(arr).all():
                raise ValueError("Invalid checkpoint tensor")
            target[k] = arr
    return agent, data["history"]


def train(path, seed, updates, digest, train_rows, validation, *, resume=False):
    agent, history = restore(path, seed, digest) if resume else (PPOAgent(CONFIG, seed), [])
    if updates < 1 or updates < len(history):
        raise ValueError("Updates must be positive and at least the saved count")
    env = SumoEnv(train_rows)
    rng = agent.policy._rng
    samples = history[-1]["samples"] if history else 0
    for update in range(len(history) + 1, updates + 1):
        rollout = [
            episode(
                env,
                int(rng.integers(len(train_rows))),
                "ppo",
                agent,
                train=True,
                stale=rng.random() < 0.1,
            )
            for _ in range(EPISODES_PER_UPDATE)
        ]
        samples += len(agent.states)
        losses = agent.update(0)
        validation_runs = evaluate(validation, "ppo", agent)
        history.append(
            {
                "update": update,
                "episodes": update * EPISODES_PER_UPDATE,
                "samples": samples,
                "mean_return": statistics.mean(r["reward"] for r in rollout),
                "rollouts": [[r["seed"], r["stale"], r["path"]] for r in rollout],
                "validation_score": statistics.mean(r["metrics"]["score"] for r in validation_runs),
                "vetoes": sum(s["veto"] is not None for r in rollout for s in r["steps"]),
                **losses,
            }
        )
        save(path, checkpoint(agent, seed, digest, history))
    return history


def compare(folder, seeds, digest, splits):
    candidates = []
    for seed in seeds:
        path = folder / f"ppo-{seed}.json"
        agent, history = restore(path, seed, digest)
        candidates.append((history[-1]["validation_score"], seed, agent, history))
    # Freeze selection before scoring any PPO on the test partition.
    _, selected, _, _ = min(candidates, key=lambda x: x[:2])
    baselines = {name: evaluate(splits["test"], name) for name in BASELINES}
    results = {}
    for val, seed, agent, history in candidates:
        name = f"ppo-{seed}"
        baselines[name] = evaluate(splits["test"], "ppo", agent)
        results[name] = {
            "validation_score": val,
            "steps": history[-1]["samples"],
            "sha256": hashlib.sha256((folder / f"{name}.json").read_bytes()).hexdigest(),
        }
    stats = {key: summary(values) for key, values in baselines.items()}

    def score(name):
        return stats[name]["metrics"]["score"]["mean"]

    champion = f"ppo-{selected}"
    incumbent = min(("joint", "fixed", "reactive", "v1"), key=score)
    paired = [
        round(a["metrics"]["score"] - b["metrics"]["score"], 4)
        for a, b in zip(baselines[champion], baselines[incumbent], strict=True)
    ]
    failures = sum(row["status"] != "OK" for rows in splits.values() for row in rows)
    qualified = (
        not failures and not stats[champion]["vetoes"] and max(paired) <= 0 and min(paired) < 0
    )
    return {
        "mode": "ISOLATED_SUMO",
        "rollouts_sha256": digest,
        "models": results,
        "selected_on_validation": champion,
        "incumbent": incumbent,
        "paired_score_deltas": paired,
        "recommended": champion if qualified else incumbent,
        "training_seed_variance": statistics.variance(score(name) for name in results)
        if len(results) > 1
        else None,
        "summaries": stats,
        "runs": baselines,
        "failed_episodes": failures,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=OUTPUT)
    parser.add_argument("--output", type=Path, default=ARTIFACTS)
    parser.add_argument("--seeds", type=int, nargs="+", default=[104, 204, 304])
    parser.add_argument("--updates", type=int, default=24)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--train-only", action="store_true", help="Skip the locked test split")
    args = parser.parse_args()
    if len(set(args.seeds)) != len(args.seeds):
        parser.error("Use distinct training seeds")
    digest, splits = load(args.data)
    args.output.mkdir(exist_ok=True, parents=True)
    for seed in args.seeds:
        h = train(
            args.output / f"ppo-{seed}.json",
            seed,
            args.updates,
            digest,
            splits["train"],
            splits["validation"],
            resume=args.resume,
        )
        print(seed, {k: v for k, v in h[-1].items() if k != "rollouts"}, flush=True)
    if args.train_only:
        return
    report = compare(args.output, args.seeds, digest, splits)
    save(args.output / "evaluation.json", report)
    print("Recommended for this SUMO experiment:", report["recommended"])


if __name__ == "__main__":
    main()
