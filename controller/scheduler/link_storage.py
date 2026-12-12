"""Conservative storage and queue forecasts for mapped SUMO turning movements."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any, Literal, get_args

from pydantic import Field, model_validator

from ai.clearance.dispatch_prediction import Record
from controller.routing.corridor_graph import SUMO_NETWORK, mapped_sumo_edge, sumo_topology
from controller.routing.gis_router import HCMCRoadGraph

PROFILE = Path(__file__).resolve().parents[2] / "data/calibration/v2/sumo_storage.json"
Kind = Literal["motorcycle", "car", "suv", "bus", "truck", "emergency_ambulance"]
Mix = dict[Kind, Annotated[int, Field(strict=True, ge=0, le=100_000)]]


class LaneWindow(Record):
    stock: Mix
    queued: Mix
    arrivals_upper: Mix
    previous_departures: Mix
    entry_free_m: Annotated[float, Field(ge=0)]

    @model_validator(mode="after")
    def queued_is_subset(self):
        if any(n > self.stock.get(k, 0) for k, n in self.queued.items()):
            raise ValueError("Stopped vehicles must be included in lane stock")
        return self


class ExitWindow(Record):
    to_edge: str
    profile: str
    observed_at: float
    window_s: Annotated[float, Field(gt=0, le=120)]
    coverage: Literal["FULL", "PARTIAL"]
    exit_open: bool | None = None
    lanes: dict[str, LaneWindow] = Field(default_factory=dict, max_length=16)
    turn_batch: dict[str, Mix] | None = Field(default=None, max_length=16)


@dataclass(frozen=True)
class StorageFixture:
    profile: str
    pitch_cm: dict[str, int]
    lengths_cm: dict[str, dict[str, int]]
    connections: dict[tuple[str, str], set[tuple[str, str]]]


@lru_cache(maxsize=1)
def fixture() -> StorageFixture:
    profile = json.loads(PROFILE.read_bytes())
    # Work in centimetres for exact comparisons at the storage boundary.
    pitch = {k: round(v["pitch_m"] * 100) for k, v in profile["classes"].items()}
    if set(pitch) != set(get_args(Kind)) or min(pitch.values()) <= 0:
        raise ValueError("Incomplete vehicle spacing calibration")
    net = ET.parse(SUMO_NETWORK).getroot()
    lengths = {
        e.attrib["id"]: {
            v.attrib["id"]: round(100 * float(v.attrib["length"])) for v in e.findall("lane")
        }
        for e in net.findall("edge")
    }
    connections: dict[tuple[str, str], set[tuple[str, str]]] = {}
    for turn in net.findall("connection"):
        origin = turn.attrib["from"]
        target = turn.attrib["to"]
        lane = f"{target}_{turn.attrib['toLane']}"
        connections.setdefault((origin, target), set()).add(
            (f"{origin}_{turn.attrib['fromLane']}", lane)
        )
    return StorageFixture(profile["profile"], pitch, lengths, connections)


def lane_forecast(data: LaneWindow, capacity: int, pitch: dict, exit_open: bool | None) -> dict:
    def footprint(mix):
        return sum(n * pitch[k] for k, n in mix.items())

    occupied = footprint(data.stock)
    arrivals = sum(data.arrivals_upper.values())
    stock = sum(data.stock.values())
    queued = sum(data.queued.values())
    departures = sum(min(n, data.previous_departures.get(k, 0)) for k, n in data.queued.items())
    if exit_open is False:
        departures = 0
    free = max(
        0, min(capacity - occupied, int(data.entry_free_m * 100)) - footprint(data.arrivals_upper)
    )
    return {
        "stock_vehicles": stock,
        "occupied_m": occupied / 100,
        "capacity_m": capacity / 100,
        "occupancy_ratio": occupied / capacity,
        "queued_vehicles": queued,
        "arrivals_upper_vehicles": arrivals,
        "estimated_departures_vehicles": departures if exit_open is not None else None,
        "stock_forecast_vehicles": stock + arrivals - departures if exit_open is not None else None,
        "queue_forecast_vehicles": queued + arrivals - departures
        if exit_open is not None
        else None,
        "queue_upper_vehicles": stock + arrivals,
        "receiving_m": free / 100 if exit_open else (0 if exit_open is False else None),
    }


def assess_turn(
    graph: HCMCRoadGraph,
    incoming: str,
    outgoing: str,
    sample: ExitWindow | None,
    now: float,
    source: str | None,
    camera_roi: dict | None,
) -> dict:
    result: dict[str, Any] = {
        "from_edge": incoming,
        "to_edge": outgoing,
        "receiving_lanes": [],
        "profile": None,
        "source": source if sample else None,
        "observed_at": sample.observed_at if sample else None,
        "window_end": None,
        "valid_until": None,
        "capacity_lane_m": None,
        "capacity_car_equivalents": None,
        "occupancy_ratio": None,
        "link_receiving_m": None,
        "stock_vehicles": None,
        "queued_vehicles": None,
        "queue_upper_vehicles": None,
        "receiving_car_equivalents": None,
        "queue_forecast_vehicles": None,
        "stock_forecast_vehicles": None,
        "estimated_departures_vehicles": None,
        "stock_if_admitted_vehicles": None,
        "queue_if_batch_stops_vehicles": None,
        "spillback_risk": "UNKNOWN",
        "uncertainty": "UNKNOWN",
        "action": "WAIT",
        "reason": "NO_DOWNSTREAM_SENSOR",
        "lanes": {},
        "camera_roi": camera_roi,
    }
    try:
        model = fixture()
    except (OSError, KeyError, TypeError, ValueError, OverflowError, ET.ParseError):
        return result | {"reason": "STORAGE_PROFILE_UNAVAILABLE"}
    network_ids, _ = sumo_topology()
    a, b = (mapped_sumo_edge(graph.edges[e], network_ids) for e in (incoming, outgoing))
    lanes = model.lengths_cm.get(b or "", {})
    allowed = {dest for _, dest in model.connections.get((a or "", b or ""), set())}
    pitch = model.pitch_cm
    result.update(
        profile=model.profile, receiving_lanes=sorted(allowed), from_sumo_edge=a, to_sumo_edge=b
    )
    if lanes:
        result.update(
            capacity_lane_m=sum(lanes.values()) / 100,
            capacity_car_equivalents=sum(lanes.values()) / pitch["car"],
        )
    if graph.edges[outgoing].closed:
        return result | {
            "action": "REVIEW_REROUTE",
            "reason": "EXIT_BLOCKED",
            "receiving_car_equivalents": 0,
        }
    if not allowed:
        return result | {"reason": "UNMAPPED_MOVEMENT"}
    if not sample:
        return result | {"reason": "PARTIAL_VISIBILITY" if camera_roi else "NO_DOWNSTREAM_SENSOR"}
    if source != "SUMO" or not 0 <= now - sample.observed_at < 10:
        return result | {"reason": "UNVERIFIED_OR_STALE_STORAGE"}
    if sample.profile != model.profile:
        return result | {"reason": "STORAGE_PROFILE_MISMATCH"}
    end = sample.observed_at + sample.window_s
    result.update(window_end=end, valid_until=min(sample.observed_at + 10, end))
    if now >= end:
        return result | {"reason": "STORAGE_WINDOW_EXPIRED"}
    if sample.to_edge != outgoing:
        return result | {"reason": "MOVEMENT_MISMATCH"}
    if sample.coverage != "FULL" or set(sample.lanes) != set(lanes):
        if sample.exit_open is False:
            return result | {
                "reason": "EXIT_BLOCKED",
                "action": "REVIEW_REROUTE",
                "receiving_car_equivalents": 0,
            }
        return result | {"reason": "PARTIAL_VISIBILITY"}
    if any(obs.entry_free_m > lanes[key] / 100 for key, obs in sample.lanes.items()):
        return result | {"reason": "ENTRY_GEOMETRY_MISMATCH"}
    rows = {k: lane_forecast(v, lanes[k], pitch, sample.exit_open) for k, v in sample.lanes.items()}
    occupied = sum(r["occupied_m"] for r in rows.values())
    result.update(
        lanes=rows,
        occupancy_ratio=occupied / (sum(lanes.values()) / 100),
        stock_vehicles=sum(r["stock_vehicles"] for r in rows.values()),
        queued_vehicles=sum(r["queued_vehicles"] for r in rows.values()),
        queue_upper_vehicles=sum(r["queue_upper_vehicles"] for r in rows.values()),
    )
    if sample.exit_open is None:
        return result | {"reason": "EXIT_STATUS_UNKNOWN"}
    room = sum(rows[k]["receiving_m"] for k in allowed)
    result.update(
        uncertainty="CONDITIONAL_SIMULATION",
        receiving_car_equivalents=room * 100 / pitch["car"],
        link_receiving_m=sum(r["receiving_m"] for r in rows.values()),
        queue_forecast_vehicles=sum(r["queue_forecast_vehicles"] for r in rows.values()),
        stock_forecast_vehicles=sum(r["stock_forecast_vehicles"] for r in rows.values()),
        estimated_departures_vehicles=sum(
            r["estimated_departures_vehicles"] for r in rows.values()
        ),
    )
    if not sample.exit_open:
        return result | {
            "action": "REVIEW_REROUTE",
            "reason": "EXIT_BLOCKED",
            "spillback_risk": "HIGH",
        }
    if any(r["occupancy_ratio"] > 1 for r in rows.values()):
        return result | {
            "reason": "LINK_OVERSATURATED",
            "spillback_risk": "HIGH",
            "receiving_car_equivalents": 0,
        }
    if all(round(rows[k]["receiving_m"] * 100) < min(pitch.values()) for k in allowed):
        return result | {"reason": "NO_RECEIVING_SPACE", "spillback_risk": "HIGH"}
    batch = sample.turn_batch
    if batch is None or set(batch) != allowed or not any(sum(m.values()) for m in batch.values()):
        return result | {"reason": "TURN_DEMAND_UNKNOWN"}
    for lane, mix in batch.items():
        required = sum(pitch[k] * v for k, v in mix.items())
        rows[lane]["turn_demand_m"] = required / 100
    if any(rows[k]["turn_demand_m"] > rows[k]["receiving_m"] for k in allowed):
        return result | {"reason": "INSUFFICIENT_RECEIVING_LANE", "spillback_risk": "HIGH"}
    admitted = sum(sum(m.values()) for m in batch.values())
    return result | {
        "action": "CAN_RECEIVE",
        "reason": "TURN_BATCH_FITS",
        "spillback_risk": "LOW_FOR_REQUESTED_BATCH",
        "stock_if_admitted_vehicles": result["stock_forecast_vehicles"] + admitted,
        "queue_if_batch_stops_vehicles": result["queue_forecast_vehicles"] + admitted,
    }


def can_drain(turn, following, downstream_window, next_window):
    # A release on a different lane or for a different class need not clear the bottleneck.
    link_pair = (following["from_sumo_edge"], following["to_sumo_edge"])
    constrained = {
        lane
        for lane in turn["receiving_lanes"]
        if turn["lanes"][lane]["receiving_m"] < turn["lanes"][lane].get("turn_demand_m", 0)
        or turn["lanes"][lane]["occupancy_ratio"] >= 1
        or turn["lanes"][lane]["receiving_m"] == 0
    }
    for origin, dest in fixture().connections.get(link_pair, ()):
        if origin in constrained:
            lane = downstream_window.lanes[origin]
            if any(
                n and lane.queued.get(k, 0) and lane.previous_departures.get(k, 0)
                for k, n in next_window.turn_batch[dest].items()
            ):
                return True
    return False


def route_storage(graph, path, windows, now, source, forecasts):
    turns = {}
    for incoming, outgoing in pairwise(path):
        turns[incoming] = assess_turn(
            graph,
            incoming,
            outgoing,
            windows.get(incoming),
            now,
            source,
            forecasts[outgoing].get("camera_roi"),
        )
    for incoming, outgoing in pairwise(path):
        turn = turns[incoming]
        following = turns.get(outgoing)
        if (
            turn["reason"]
            in {"NO_RECEIVING_SPACE", "LINK_OVERSATURATED", "INSUFFICIENT_RECEIVING_LANE"}
            and following
            and following["action"] == "CAN_RECEIVE"
            and turn["estimated_departures_vehicles"] > 0
            and can_drain(turn, following, windows[incoming], windows[outgoing])
        ):
            turn.update(action="DRAIN_DOWNSTREAM_FIRST", drain_to_edge=following["to_edge"])
    return turns
