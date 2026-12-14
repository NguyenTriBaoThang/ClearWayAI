"""Bounded robust search over protected SUMO schedules. No actuator interface."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import asdict, dataclass
from itertools import product
from time import monotonic

from controller.scheduler.inflow_gating import ALL_RED_S, HOLD_S, MAX_WAIT_S, YELLOW_S
from controller.scheduler.joint_drain_gate import FORECASTS, STEP_S, Action, UnsafeProgram, Window

HORIZON_S = 120
BUDGET_S = 15.0
MAX_EXTRA_S = 2 * STEP_S
POLICIES = ("no_gating", "fixed_gating", "rolling")


@dataclass(frozen=True)
class Impact:
    ev_delay_s: float
    civilian_delay_vehicle_s: float
    side_p95_wait_s: float
    spillback_lane_s: float
    transitions: int
    recovery_s: float

    def score(self) -> float:
        if any(not math.isfinite(x) or x < 0 for x in asdict(self).values()):
            raise UnsafeProgram("INCOMPLETE_COST")
        return round(
            8 * self.ev_delay_s
            + self.civilian_delay_vehicle_s
            + 4 * self.side_p95_wait_s
            + 20 * self.spillback_lane_s
            + 2 * self.transitions
            + 2 * self.recovery_s,
            4,
        )


def veto(window: Window, plan: Action, used_s: int) -> str | None:
    """Pre-screen every proposal, including a request to continue ordinary service."""
    if (
        used_s not in (0, STEP_S, MAX_EXTRA_S)
        or plan.extend_drain_s not in (0, STEP_S, MAX_EXTRA_S)
        or plan.defer_turn_s not in (0, HOLD_S)
        or used_s + plan.extend_drain_s > MAX_EXTRA_S
    ):
        return "OUTSIDE_PROGRAM"
    if not 0 <= window.now - window.observed_at <= 0.5:
        return "STALE_OBSERVATION"
    if window.pedestrian_clear is not True or window.priority_clear is not True:
        return "CLEARANCE_UNVERIFIED"
    supply = window.receiving_free_m
    if supply is None or not math.isfinite(supply) or not 0 < window.admission_upper_m <= supply:
        return "DOWNSTREAM_CAPACITY"
    if window.side_queue_upper is None or not 0 <= window.side_queue_upper < window.side_storage:
        return "SIDE_STORAGE"
    remaining = window.remaining_nominal_green_s
    if not math.isfinite(remaining) or remaining < 0:
        return "UNKNOWN_GREEN"
    wait_limit = MAX_WAIT_S - remaining - plan.extend_drain_s - YELLOW_S - ALL_RED_S
    if window.side_oldest_s is None or not 0 <= window.side_oldest_s <= wait_limit:
        return "SIDE_WAIT_LIMIT"
    return window.veto(plan)


def decide(
    window: Window,
    policy: str,
    used_s: int,
    project: Callable[[Action, str, float], Impact],
    *,
    budget_s: float = BUDGET_S,
    clock=monotonic,
):
    """Rank complete forecasts, commit only the current prefix and discard partial searches."""
    if policy not in POLICIES or not math.isfinite(budget_s) or budget_s < 0:
        raise ValueError("Invalid policy or decision budget")
    deadline = clock() + budget_s
    gate = int(HOLD_S) if window.gate_decision.get("action") == "DEFER_TURN" else 0
    if policy == "rolling":
        plans = [
            Action(d, h) for d, h in product(range(0, MAX_EXTRA_S + 1, STEP_S), (0, int(HOLD_S)))
        ]
    else:
        plans = [Action(0, gate if policy == "fixed_gating" else 0)]
    rows = []
    feasible: dict[Action, float] = {}
    timeout = False
    for plan in plans:
        row: dict = {"plan": asdict(plan), "rejected": veto(window, plan, used_s), "forecast": {}}
        rows.append(row)
        if row["rejected"]:
            continue
        try:
            for scenario in FORECASTS:
                left = deadline - clock()
                if timeout or left <= 0:
                    raise TimeoutError
                outcome = project(plan, scenario, left)
                cost = outcome.score()
                if clock() >= deadline:
                    raise TimeoutError
                row["forecast"][scenario] = {**asdict(outcome), "score": cost}
            worst = max(f["score"] for f in row["forecast"].values())
            row["worst_score"] = worst
            # Plans are visited by increasing extension. Every possible stopping
            # point must itself pass both forecasts in case the next update is lost.
            if (
                plan.extend_drain_s
                and Action(plan.extend_drain_s - STEP_S, plan.defer_turn_s) not in feasible
            ):
                row["rejected"] = "UNVERIFIED_SHORTER_PROGRAM"
            else:
                feasible[plan] = worst
        except (TimeoutError, OSError) as exc:
            timeout = True
            row["rejected"] = "TIMEOUT" if isinstance(exc, TimeoutError) else "SOLVER_UNAVAILABLE"
        except UnsafeProgram as exc:
            row["rejected"] = str(exc)
    if feasible and clock() >= deadline:
        timeout = True
    chosen = None
    reason = "TIMEOUT" if timeout else "INFEASIBLE"
    if any(row["rejected"] == "SOLVER_UNAVAILABLE" for row in rows):
        reason = "SOLVER_UNAVAILABLE"
    if feasible and not timeout:
        chosen = min(feasible, key=feasible.__getitem__)
        reason = "LOWEST_WORST_SCORE" if policy == "rolling" else "BASELINE"
    # At A we can plan for a future B extension. Wait for B's own fresh boundary before applying it.
    prefix = None
    if chosen is not None:
        prefix = Action(
            0 if window.remaining_nominal_green_s else min(STEP_S, chosen.extend_drain_s),
            chosen.defer_turn_s,
        )
    return prefix, {
        "source": "SUMO",
        "mode": "ISOLATED_SUMO",
        "at_sim_s": window.now,
        "policy": policy,
        "observation": asdict(window),
        "used_drain_s": used_s,
        "budget_s": budget_s,
        "horizon_s": HORIZON_S,
        "reason": reason,
        "candidates": rows,
        "selected": asdict(chosen) if chosen is not None else None,
        "committed": asdict(prefix) if prefix is not None else None,
        "fallback": "KEEP_REVIEWED_PROGRAM"
        if prefix is None and window.nominal_reviewed
        else "STOP_REPLAY"
        if prefix is None
        else None,
    }
