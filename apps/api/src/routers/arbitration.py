"""One signed review at a time for the isolated SUMO multi-vehicle exercise."""

import secrets
import subprocess
import time
from threading import Lock
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import Field

from ai.clearance.dispatch_prediction import Record
from apps.api.src import dispatch_access
from controller.scheduler.mission_arbitration import Batch
from simulation.experiments.evaluate_mission_arbitration import exercise

BASE = "/api/v2/dispatch/console/arbitration"
router = APIRouter(
    prefix=BASE,
    tags=["Dispatch command center"],
    dependencies=[Depends(dispatch_access.require_operator)],
)
lock = Lock()
pending: tuple[str, str, float, Batch, dict] | None = None


class Approval(Record):
    mode: Literal["SIMULATION"]
    proposal_id: str = Field(min_length=32, max_length=32)


def run(batch: Batch, plan: dict | None = None):
    try:
        return exercise(batch, plan)
    except (OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, "Check local SUMO and netconvert. No verified result.") from exc
    except (ValueError, KeyError) as exc:
        raise HTTPException(
            409, "Schedule or simulation failed verification. Review again."
        ) from exc


@router.post("/review")
def review(batch: Batch, response: Response):
    global pending
    response.headers["Cache-Control"] = "no-store"
    with lock:
        pending = None
        plan = run(batch)
        if not plan["slots"]:
            return plan
        token = secrets.token_hex(16)
        pending = (dispatch_access.access.boot, token, time.monotonic() + 30, batch, plan)
        return plan | {"proposal_id": token, "valid_until": plan["as_of"] + 30}


@router.post("/approve")
def approve(req: Approval, response: Response):
    global pending
    response.headers["Cache-Control"] = "no-store"
    with lock:
        if (
            not pending
            or pending[0] != dispatch_access.access.boot
            or pending[1] != req.proposal_id
            or time.monotonic() >= pending[2]
        ):
            raise HTTPException(409, "Review this batch again. Approval expired or superseded.")
        _, _, _, batch, plan = pending
        pending = None
        return run(batch, plan)
