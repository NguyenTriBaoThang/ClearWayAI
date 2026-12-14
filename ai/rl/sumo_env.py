"""Gymnasium replay of counterfactual SUMO branches. No device or server interface."""

from dataclasses import replace

import gymnasium as gym
import numpy as np

from controller.scheduler.joint_drain_gate import FORECASTS, UnsafeProgram, Window
from controller.scheduler.rolling_gate_drain import Impact, veto
from simulation.experiments.ppo_rollouts import ACTIONS

FEATURES = (
    "clock",
    "ev_distance",
    "cross_count",
    "forecast_width",
    "free",
    "admission",
    "side_wait",
    "side_load",
    "remaining_green",
    "used",
    "turn_grant",
    "fresh",
)


def shield(review, *, stale=False):
    """Recheck the immediate prefix. Never authorize a partial or timed-out search."""
    window = Window(**review["observation"])
    if not window.nominal_reviewed or review["fallback"] == "STOP_REPLAY":
        raise UnsafeProgram("NO_REVIEWED_PROGRAM")
    if stale:
        window = replace(window, observed_at=window.now - 1)
    reasons = [None]  # Continuing the reviewed program is always the fail-safe.
    for action in ACTIONS[1:]:
        reason = veto(window, action, review["used_drain_s"])
        if action.extend_drain_s and window.remaining_nominal_green_s:
            reason = reason or "WAIT_FOR_BOUNDARY"
        if review["fallback"] or review["reason"] != "LOWEST_WORST_SCORE":
            reason = reason or review["reason"]
        row = next((r for r in review["candidates"] if r["plan"] == vars(action)), None)
        if row is None or set(row["forecast"]) != set(FORECASTS):
            reason = reason or (row and row["rejected"]) or "INCOMPLETE_FORECAST"
        elif row["rejected"]:
            reason = reason or row["rejected"]
        reasons.append(reason)
    return np.array([reason is None for reason in reasons]), reasons


def cost(metrics):
    measured = Impact(**{k: metrics[k] for k in Impact.__dataclass_fields__})
    if measured.score() != metrics["score"]:
        raise UnsafeProgram("INCONSISTENT_COST")
    return measured.score()


class SumoEnv(gym.Env):
    """One complete episode per paired case. Only the current observation is exposed."""

    metadata = {"render_modes": []}

    def __init__(self, rows):
        super().__init__()
        if not rows or any(r["status"] != "OK" for r in rows):
            raise UnsafeProgram("INCOMPLETE_SUMO_RUN")
        self.rows = rows
        self.action_space = gym.spaces.Discrete(len(ACTIONS))
        self.observation_space = gym.spaces.Box(0, 1, (len(FEATURES),), dtype=np.float32)
        self.done = True

    @property
    def node(self):
        return self.case["nodes"][self.path]

    def action_masks(self):
        if self.done:
            raise gym.error.ResetNeeded("Reset before choosing a prefix")
        return shield(self.node["review"], stale=self.stale)[0]

    def observation(self):
        return self.features(self.case, self.node["review"], self.stale)

    @staticmethod
    def features(case, review, stale=False):
        """The same current-state encoding is used in live SUMO rollouts and replay."""
        w = Window(**review["observation"])
        return np.clip(
            np.array(
                [
                    w.now / 60,
                    case["distance"] / 200,
                    case["cross"] / 8,
                    1 if case["band"] == "wide" else 0.2,
                    w.receiving_free_m / 300,
                    w.admission_upper_m / 300,
                    w.side_oldest_s / 60,
                    w.side_queue_upper / w.side_storage,
                    w.remaining_nominal_green_s / 10,
                    review["used_drain_s"] / 12,
                    w.gate_decision["action"] == "DEFER_TURN",
                    not stale and 0 <= w.now - w.observed_at <= 0.5,
                ],
                dtype=np.float32,
            ),
            0,
            1,
        )

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        opts = options or {}
        index = opts["index"] if "index" in opts else self.np_random.integers(len(self.rows))
        self.case = self.rows[index]
        self.path = ""
        self.done = False
        self.stale = opts.get("stale", False)
        return self.observation(), {"action_mask": self.action_masks()}

    def step(self, action):
        if self.done:
            raise gym.error.ResetNeeded("Episode ended")
        if not self.action_space.contains(action):
            raise ValueError("Unknown prefix")
        mask, reasons = shield(self.node["review"], stale=self.stale)
        applied = int(action) if mask[action] else 0
        self.path += str(applied)
        if self.path not in self.case["nodes"]:
            raise UnsafeProgram("UNVERIFIED_BRANCH")
        result = {
            "requested": int(action),
            "applied": applied,
            "veto": reasons[action],
            "allowed": np.flatnonzero(mask).tolist(),
        }
        reward = -10.0 if reasons[action] else 0.0
        self.done = "metrics" in self.node
        if self.done:
            result.update(self.node)
            # Fixed-program control variate is only used after termination.
            fixed = ""
            while "metrics" not in self.case["nodes"][fixed]:
                fixed += "0"
            reward += (
                cost(self.case["nodes"][fixed]["metrics"]) - cost(self.node["metrics"])
            ) / 1000
            obs = np.zeros(self.observation_space.shape, dtype=np.float32)
        else:
            obs = self.observation()
            result["action_mask"] = self.action_masks()
        return obs, reward, self.done, False, result
