"""Directed feeder forks and conservative diversion checks for isolated replay."""

from __future__ import annotations

from itertools import pairwise
from typing import Annotated

from pydantic import Field, StrictBool, model_validator

from ai.clearance.dispatch_prediction import Record
from controller.routing.corridor_graph import QUEUED_VEHICLE_SPACE_M
from controller.routing.gis_router import RoadEdge
from controller.routing.traffic_route import edge_eta
from controller.scheduler.inflow_gating import HOLD_S, MAX_WAIT_S

Count = Annotated[int, Field(strict=True, ge=0, le=100000)]
COMPLIANCE = (0, 25, 50, 75, 100)


class Load(Record):
    observed_at: float
    queued: Count
    stock: Count
    arrivals_upper: Count
    storage: Annotated[int, Field(strict=True, gt=0)]
    exit_open: StrictBool
    emergency_access_clear: StrictBool | None = None

    @model_validator(mode="after")
    def consistent(self):
        if self.queued > self.stock:
            raise ValueError("Queue exceeds observed stock")
        return self


class FeederStudy(Record):
    approach: str
    feeder: str
    destination: str
    parallel: list[str] = Field(min_length=1, max_length=20)
    loads: dict[str, Load] = Field(max_length=21)
    diversion_upper: Annotated[int, Field(strict=True, gt=0, le=100000)]
    oldest_wait_s: float = Field(ge=0)
    service_vps_lower: float = Field(gt=0.001, le=10)


def legal_turn(edges, forbidden, a, b):
    first, second = edges.get(a), edges.get(b)
    return bool(
        first
        and second
        and first.to_node == second.from_node
        and first.from_node != second.to_node
        and (a, b) not in forbidden
        and all(
            not e.closed and e.max_width_m >= 2.1 and e.max_height_m >= 2.8 for e in (first, second)
        )
    )


def feeder_forks(edges: dict[str, RoadEdge], forbidden, route: list[str], incoming: str):
    """Index possible approach → branch → priority link movements and parallel first hops."""
    onward = dict(pairwise(route)).get(incoming)
    if not onward or onward not in edges:
        return {}
    protected = {n for k in route for n in (edges[k].from_node, edges[k].to_node)}
    forks = {}
    for feeder, e in edges.items():
        if e.from_node in protected or not legal_turn(edges, forbidden, feeder, onward):
            continue
        for approach in edges:
            if not legal_turn(edges, forbidden, approach, feeder):
                continue
            forks[approach, feeder] = sorted(
                k
                for k, r in edges.items()
                if r.to_node not in protected and legal_turn(edges, forbidden, approach, k)
            )
    return forks


def blocked_edges(graph, reservation, route_id, now):
    """Respect the latest reviewed traffic snapshot for both VMS input formats."""
    if not reservation or reservation.route_id != route_id:
        return set()
    denied = set()
    for key, sample in reservation.traffic.items():
        travel = edge_eta(graph.edges[key], sample, now)
        if travel["eta_s"] is None or travel["storage_free"] == 0 or not sample.scene_access:
            denied.add(key)
    return denied


def seats(edge, load):
    return min(load.storage, int(edge.length_m // QUEUED_VEHICLE_SPACE_M) * edge.lanes)


def review(edges, forbidden, route, incoming, study: FeederStudy, now, *, blocked=frozenset()):
    """The gate must be safe even at zero uptake. Size the bypass for full uptake."""
    feeder, parallel = study.feeder, study.parallel
    keys = [feeder, *parallel]
    samples = [study.loads[k] for k in keys if k in study.loads]
    expiry = min((s.observed_at + 10 for s in samples), default=now + 10)
    result: dict = {
        "feeder": feeder,
        "approach": study.approach,
        "parallel": parallel,
        "expires_at": expiry,
        "gate_safe": False,
        "queue_upper": None,
        "receiving": None,
        "wait_upper_s": None,
        "risk": "UNKNOWN",
        "parallel_receiving": None,
        "scenarios": [],
    }

    def finish(reason):
        return result | {"reason": reason, "allowed": reason == "AVAILABLE"}

    forks = feeder_forks(edges, forbidden, route, incoming)
    if (study.approach, feeder) not in forks or {study.approach, feeder}.intersection(blocked):
        return finish("INVALID_FEEDER")
    load = study.loads.get(feeder)
    if not load or not 0 <= now - load.observed_at < 10:
        return finish("FEEDER_UNKNOWN")
    if not load.exit_open or load.emergency_access_clear is not True:
        return finish("ACCESS_UNVERIFIED")
    if study.diversion_upper > load.arrivals_upper:
        return finish("INCONSISTENT_DEMAND")
    capacity = seats(edges[feeder], load)
    queue = load.queued + load.arrivals_upper
    free = capacity - load.stock - load.arrivals_upper
    wait = study.oldest_wait_s + (now - load.observed_at) + HOLD_S + queue / study.service_vps_lower
    risk = "FULL" if free <= 0 else "HIGH" if free <= 0.2 * capacity else "LOW"
    result.update(queue_upper=queue, receiving=max(0, free), wait_upper_s=round(wait, 3), risk=risk)
    if wait >= MAX_WAIT_S:
        return finish("MAX_WAIT")
    if free <= 0:
        return finish("FEEDER_SPILLBACK")
    result["gate_safe"] = True
    result["expires_at"] = min(expiry, now + MAX_WAIT_S - wait)
    if (
        parallel[0] not in forks[study.approach, feeder]
        or any(not legal_turn(edges, forbidden, a, b) for a, b in pairwise(parallel))
        or blocked.intersection(parallel)
    ):
        return finish("ILLEGAL_PATH")
    nodes = [
        edges[study.approach].from_node,
        edges[feeder].from_node,
        *[edges[k].to_node for k in parallel],
    ]
    protected = {n for k in route for n in (edges[k].from_node, edges[k].to_node)}
    if (
        nodes[-1] != study.destination
        or len(nodes) != len(set(nodes))
        or protected.intersection(nodes)
    ):
        return finish("PROTECTED_OR_WRONG_EXIT")
    if len(samples) != len(keys) or any(not 0 <= now - s.observed_at < 10 for s in samples):
        return finish("PARALLEL_UNKNOWN")
    if any(not s.exit_open or s.emergency_access_clear is not True for s in samples):
        return finish("ACCESS_UNVERIFIED")
    available = min(
        seats(edges[k], s) - s.stock - s.arrivals_upper
        for k, s in zip(parallel, samples[1:], strict=True)
    )
    result["parallel_receiving"] = max(0, available)
    for pct in COMPLIANCE:
        diverted = study.diversion_upper * pct // 100
        result["scenarios"].append(
            {
                "compliance_pct": pct,
                "diverted": diverted,
                "queue_upper": queue - diverted,
                "parallel_remaining": available - diverted,
            }
        )
    return finish("AVAILABLE" if available > study.diversion_upper else "PARALLEL_FULL")
