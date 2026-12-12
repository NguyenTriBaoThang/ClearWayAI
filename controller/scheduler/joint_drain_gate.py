"""Bounded rollout search at the two protected service boundaries in the SUMO fixture."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import asdict, dataclass
from itertools import product
from time import monotonic
from typing import Literal

from controller.scheduler.inflow_gating import ALL_RED_S, HOLD_S, MAX_WAIT_S, YELLOW_S

STEP_S = 6
HORIZON_S = 60
FORECASTS = ("early_platoon", "late_platoon")
Policy = Literal["no_gating", "fixed_gating", "joint"]


@dataclass(frozen=True)
class Action:
    extend_drain_s: int = 0
    defer_turn_s: int = 0


@dataclass(frozen=True)
class Window:
    now: int
    observed_at: float
    gate_decision: dict
    drain_at_boundary: bool
    receiving_free_m: float | None
    admission_upper_m: float
    side_oldest_s: float | None
    side_queue_upper: int | None
    side_storage: int
    pedestrian_clear: bool | None
    priority_clear: bool | None
    # Set only after the adapter verifies the protected continuation at this boundary.
    nominal_reviewed: bool
    remaining_nominal_green_s: float = 0

    def veto(self, action: Action) -> str | None:
        if not self.nominal_reviewed:
            return "NO_REVIEWED_PROGRAM"
        if not (action.extend_drain_s or action.defer_turn_s):
            return None
        if not 0 <= self.now - self.observed_at <= 0.5:
            return "STALE_OBSERVATION"
        if action.defer_turn_s and (
            self.gate_decision.get("action") != "DEFER_TURN"
            or self.gate_decision.get("start_sim_s") != self.now
            or self.gate_decision.get("duration_s") != action.defer_turn_s
        ):
            return "NO_CURRENT_T74_GRANT"
        if self.pedestrian_clear is not True or self.priority_clear is not True:
            return "CLEARANCE_UNVERIFIED"
        if action.extend_drain_s:
            if not self.drain_at_boundary:
                return "DRAIN_GREEN_ENDED"
            if (
                self.receiving_free_m is None
                or not math.isfinite(self.receiving_free_m)
                or not 0 < self.admission_upper_m <= self.receiving_free_m
            ):
                return "DOWNSTREAM_CAPACITY"
            wait_limit = MAX_WAIT_S - self.remaining_nominal_green_s - STEP_S - YELLOW_S - ALL_RED_S
            if self.side_oldest_s is None or not 0 <= self.side_oldest_s <= wait_limit:
                return "SIDE_WAIT_LIMIT"
            if self.side_queue_upper is None or not 0 <= self.side_queue_upper < self.side_storage:
                return "SIDE_STORAGE"
        return None


@dataclass(frozen=True)
class Costs:
    ev_stopped_s: float
    civilian_stopped_vehicle_s: float
    side_spillback_lane_s: float
    excessive_hold_s: float
    signal_switches: int

    def objective(self) -> float:
        values = asdict(self)
        if any(not math.isfinite(v) or v < 0 for v in values.values()):
            raise ValueError("Incomplete rollout cost")
        return (
            8 * self.ev_stopped_s
            + self.civilian_stopped_vehicle_s
            + 20 * self.side_spillback_lane_s
            + self.excessive_hold_s
            + 2 * self.signal_switches
        )


@dataclass(frozen=True)
class Projection:
    costs: Costs
    veto: str | None = None


class UnsafeProgram(ValueError):
    """The SUMO adapter could not verify the candidate phase program."""


def choose(
    window: Window,
    policy: Policy,
    project: Callable[[Action, str, float], Projection],
    *,
    budget_s=30.0,
    clock=monotonic,
):
    """Score one control interval, with nominal tail service and fresh evidence at the next boundary."""
    if policy not in ("joint", "fixed_gating", "no_gating"):
        raise ValueError("Unknown control policy")
    deadline = clock() + budget_s
    candidates = [Action(d, h) for d, h in product((0, STEP_S), (0, int(HOLD_S)))]
    mask = {action: window.veto(action) for action in candidates}
    entries: dict[Action, dict] = {
        a: {"action": asdict(a), "veto": mask[a], "projections": {}} for a in candidates
    }
    scores: dict[Action, float] = {}

    def fallback():
        # T74 owns the validated turn prefix. The pre-existing B program resumes at this boundary.
        return next((a for a in (Action(0, int(HOLD_S)), Action()) if not mask[a]), None)

    chosen = None
    if policy == "no_gating":
        chosen = Action() if not mask[Action()] else None
        reason = "NOMINAL_BASELINE"
    elif policy == "fixed_gating":
        chosen, reason = fallback(), "T74_BASELINE"
    else:
        try:
            for action in candidates:
                if mask[action]:
                    continue
                outcomes = []
                for scenario in FORECASTS:
                    remaining = deadline - clock()
                    if remaining <= 0:
                        raise TimeoutError
                    try:
                        prediction = project(action, scenario, remaining)
                    except UnsafeProgram as exc:
                        mask[action] = entries[action]["veto"] = str(exc)
                        break
                    if clock() >= deadline:
                        raise TimeoutError
                    try:
                        score = prediction.costs.objective()
                    except ValueError:
                        mask[action] = entries[action]["veto"] = "INCOMPLETE_PROJECTION"
                        break
                    entries[action]["projections"][scenario] = asdict(prediction.costs) | {
                        "objective": score
                    }
                    if prediction.veto:
                        mask[action] = entries[action]["veto"] = prediction.veto
                        break
                    outcomes.append(score)
                if not mask[action]:
                    scores[action] = max(outcomes)
                    entries[action]["worst_objective"] = scores[action]
            chosen = min(scores, key=scores.__getitem__) if scores else None
            reason = "LOWEST_WORST_CASE" if chosen is not None else "INFEASIBLE"
        except TimeoutError:
            reason, chosen = "TIMEOUT_T74_FALLBACK", fallback()
    return chosen, {
        "mode": "ISOLATED_SUMO",
        "policy": policy,
        "at_sim_s": window.now,
        "observed_at_sim_s": window.observed_at,
        "horizon_s": HORIZON_S,
        "reason": reason,
        "selected": asdict(chosen) if chosen is not None else None,
        "status": "SELECTED" if chosen is not None else "BLOCKED",
        "candidates": list(entries.values()),
    }
