"""Advisory preparation windows. No grants or phase commands."""

from __future__ import annotations

import json
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ai.clearance import plan_models as pm
from ai.clearance.uncertainty import EPISODES, FOLDER, interval


def deadline_window(eta_lower, eta_upper, clearance, transition, buffer):
    """Start by the earliest implied deadline, retaining the late endpoint for explanation."""
    empty = {"trigger_in_s": None, "latest_estimate_s": None}
    upper = clearance.get("upper_s")
    lower = clearance.get("lower_s")
    values = (eta_lower, eta_upper, transition, buffer, upper)
    if any(v is None or not math.isfinite(v) or v < 0 for v in values) or eta_lower > eta_upper:
        return empty
    if lower is not None and (not math.isfinite(lower) or not 0 <= lower <= upper):
        return empty
    return {
        "trigger_in_s": eta_lower - upper - transition - buffer,
        "latest_estimate_s": eta_upper - lower - transition - buffer if lower is not None else None,
    }


class PlanWindow(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    source: Literal["SUMO"]
    link: str
    as_of_s: float
    eta_lower_s: float = Field(ge=0)
    eta_upper_s: float = Field(ge=0)
    buffer_s: float = Field(ge=0)
    coverage_pct: Literal[80, 90, 95]
    gate_hold_s: Literal[0, 24]
    drain_green_s: Literal[16, 34]
    replay_seed: int | None = Field(default=None, ge=92031, le=92050)
    drain_delay_s: float | None = None
    history: list[dict[str, float | None]] | None = Field(default=None, max_length=5)

    @model_validator(mode="after")
    def validate_window(self):
        if self.eta_upper_s < self.eta_lower_s:
            raise ValueError("Reversed ETA interval")
        if self.replay_seed is not None and (
            self.history is not None or self.drain_delay_s is not None
        ):
            raise ValueError("Replay uses its own history and phase delay")
        return self


def advisory(req: PlanWindow):
    history, delay = req.history, req.drain_delay_s
    if req.replay_seed is not None:
        report = json.loads((FOLDER / "evaluation.json").read_bytes())
        if pm.digest(EPISODES) != report["episodes_sha256"]:
            raise ValueError("Replay mismatch")
        sample = next(
            s
            for s in json.loads(EPISODES.read_bytes())["scenarios"]
            if s["seed"] == req.replay_seed and s["split"] == "evaluation"
        )
        history = sample["history"]
        delay = sample["demand"]["drain_delay_s"]
    plan = {
        "gate_hold_s": req.gate_hold_s,
        "drain_extra_s": req.drain_green_s - 16,
        "gate_green_s": [pm.DECISION + req.gate_hold_s, 36],
        "drain_green_s": [pm.DECISION + delay if delay is not None else None, req.drain_green_s],
    }
    prediction = interval(history, plan, req.as_of_s, req.link, req.coverage_pct)
    # T91 already measures from the decision, including the wait for green.
    schedule = deadline_window(req.eta_lower_s, req.eta_upper_s, prediction, 0, req.buffer_s)
    trigger = schedule["trigger_in_s"]
    return {
        "source": "T79_DBP_SUMO",
        "mode": "SIMULATION",
        "as_of_s": req.as_of_s,
        "link": req.link,
        "replay_seed": req.replay_seed,
        "real_actuator_permitted": False,
        "eta": {"basis": "SCENARIO_INPUT", "lower_s": req.eta_lower_s, "upper_s": req.eta_upper_s},
        "plan": plan,
        "clearance": prediction,
        "buffer_s": req.buffer_s,
        "decision": "UNKNOWN" if trigger is None else "DUE" if trigger <= 0 else "WAIT",
        "deadline_s": None if trigger is None else req.as_of_s + trigger,
        "rule": "ETA_LOWER_MINUS_CLEARANCE_UPPER_MINUS_BUFFER",
        **schedule,
    }
