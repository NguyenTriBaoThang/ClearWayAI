"""Atomic bookings for simultaneous requests in the isolated node A simulation."""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from functools import lru_cache
from itertools import combinations, permutations
from typing import Literal

from pydantic import Field, StrictBool, model_validator

from ai.clearance.dispatch_prediction import Record
from controller.routing.corridor_graph import SUMO_NETWORK
from controller.safety.signal_safety_gateway import SignalColor, SignalSafetyGateway
from controller.scheduler.inflow_gating import ALL_RED_S, YELLOW_S

# Only straight movements in the local protected-approach program.
MOVEMENTS = {
    "WEST": ("edge_west_to_a", "edge_a_to_b", "eb"),
    "SOUTH": ("edge_sa_to_a", "edge_a_to_na", "nb"),
    "EAST": ("edge_b_to_a", "edge_a_to_west", "wb"),
    "NORTH": ("edge_na_to_a", "edge_a_to_sa", "sb"),
}
FLEET = {
    "AMB-115": "emergency_ambulance",
    "AMB-339": "emergency_ambulance",
    "FIRE-01": "emergency_fire",
}
CLEARANCE = YELLOW_S + ALL_RED_S


class Request(Record):
    vehicle: Literal["AMB-115", "AMB-339", "FIRE-01"]
    approach: Literal["WEST", "SOUTH", "EAST", "NORTH"]
    priority: int = Field(ge=1, le=3, strict=True)
    expires_s: int = Field(ge=0, le=300, strict=True)
    cancelled: StrictBool = False


class Batch(Record):
    mode: Literal["SIMULATION"]
    requests: list[Request] = Field(min_length=2, max_length=3)
    max_wait_s: int = Field(ge=0, le=60, strict=True)

    @model_validator(mode="after")
    def distinct_vehicles(self):
        if len({r.vehicle for r in self.requests}) != len(self.requests):
            raise ValueError("Duplicate emergency vehicle")
        return self


@lru_cache(maxsize=1)
def dimensions() -> dict[str, dict[str, float]]:
    types = ET.parse(SUMO_NETWORK.with_name("vtypes.add.xml"))
    return {
        node.attrib["id"]: {
            k: float(node.attrib[k]) for k in ("length", "height", "width", "minGap", "accel")
        }
        for node in types.findall("vType")
        if node.attrib["id"] in FLEET.values()
    }


def service_seconds(size: dict, lane_width: float) -> int:
    # Fixture bay length and vertical clearance are simulation assumptions.
    if not (
        size["width"] + 0.5 <= lane_width
        and size["height"] <= 4.0
        and size["length"] + size["minGap"] <= 12
    ):
        raise ValueError("Vehicle outside the demo clearance envelope")
    return 10 + math.ceil((size["length"] + size["minGap"]) / 4)


def conflict(a: Request, b: Request) -> str:
    if a.approach == b.approach:
        return "SHARED_SEGMENTS"
    if {a.approach, b.approach} in ({"WEST", "EAST"}, {"NORTH", "SOUTH"}):
        return "OPPOSING_APPROACHES"
    return "CROSSING"


def schedule(batch: Batch, widths: dict[str, float]) -> dict:
    """Enumerate at most six orders. Never hold a partial route while waiting for another."""
    active = [r for r in batch.requests if not r.cancelled and r.expires_s > 0]
    output = {
        "source": "SUMO_NODE_A",
        "mode": batch.mode,
        "max_wait_s": batch.max_wait_s,
        "requests": [
            r.model_dump()
            | {
                "status": "CANCELLED"
                if r.cancelled
                else "EXPIRED"
                if not r.expires_s
                else "REQUESTED"
            }
            for r in batch.requests
        ],
        "conflicts": [
            {"vehicles": [a.vehicle, b.vehicle], "reason": conflict(a, b)}
            for a, b in combinations(active, 2)
        ],
        "slots": [],
        "stages": [],
        "real_actuator_permitted": False,
    }
    if not active:
        return output | {"status": "RELEASED", "reason": "NO_ACTIVE_REQUESTS"}
    gateway = SignalSafetyGateway()
    choices = []
    for order in permutations(active):
        slots: list[dict] = []
        stages: list[dict] = []
        t = 0.0
        for request in order:
            origin, exit_edge, _ = MOVEMENTS[request.approach]
            size = dimensions()[FLEET[request.vehicle]]
            duration = service_seconds(size, min(widths[origin], widths[exit_edge]))
            if stages and stages[-1]["approach"] == request.approach:
                stages[-1]["green_s"] += duration
            else:
                if stages:
                    t += CLEARANCE
                stages.append({"approach": request.approach, "green_s": duration})
            if t > batch.max_wait_s or t + duration > request.expires_s:
                break
            slots.append(
                {
                    "vehicle": request.vehicle,
                    "priority": request.priority,
                    "approach": request.approach,
                    "segments": [origin, "node_a", exit_edge],
                    "start_s": t,
                    "end_s": t + duration,
                    "dimensions_m": {k: size[k] for k in ("length", "width", "height")},
                }
            )
            t += duration
        else:
            # Strict operator tier first among feasible orders. Within tiers minimize worst wait.
            rank = tuple(
                sorted((s["start_s"] for s in slots if s["priority"] == p), reverse=True)
                for p in (1, 2, 3)
            )
            choices.append(((rank, sum(s["start_s"] for s in slots)), slots, stages))
    if not choices:
        return output | {"status": "BLOCKED", "reason": "WAIT_OR_EXPIRY_LIMIT"}
    _, slots, stages = min(choices, key=lambda item: item[0])
    for name in MOVEMENTS:
        if not any(s["approach"] == name for s in stages):
            stages.append({"approach": name, "green_s": 10})
    for stage in stages:
        colors = dict.fromkeys(("eb", "wb", "nb", "sb"), SignalColor.RED)
        colors[MOVEMENTS[stage["approach"]][2]] = SignalColor.GREEN
        check = gateway.review_advisory_window(colors, CLEARANCE, stage["green_s"])
        if check != "ADVISORY_WINDOW_ACCEPTED":
            raise ValueError(check)
    ranks = [slot["priority"] for slot in slots]
    return output | {
        "status": "AWAITING_APPROVAL",
        "reason": "FEASIBLE_PRIORITY_ORDER" if ranks == sorted(ranks) else "DEADLINE_REORDER",
        "slots": slots,
        "stages": stages,
        "feasible_orders": len(choices),
    }
