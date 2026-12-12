"""Zone-scoped, process-local publication for the simulated dispatch network."""

from __future__ import annotations

from collections import Counter
from typing import Annotated
from uuid import uuid4

from pydantic import Field, StrictBool

from ai.clearance.dispatch_prediction import Record
from controller.routing.corridor_graph import QUEUED_VEHICLE_SPACE_M
from controller.routing.gis_router import HCMCRoadGraph

Count = Annotated[int, Field(ge=0, strict=True)]


class AlternativeObservation(Record):
    edge_id: str
    observed_at: float
    queued_vehicles: Count
    arrivals_upper: Count
    diversion_upper: Annotated[int, Field(gt=0, strict=True)]
    storage_vehicles: Annotated[int, Field(gt=0, strict=True)]
    exit_open: StrictBool


def checked_alternative(graph, route, incoming, sample, now):
    if sample is None or not 0 <= now - sample.observed_at < 10 or not sample.exit_open:
        return None
    edge = graph.edges.get(sample.edge_id)
    approach = graph.edges[incoming]
    if (
        not edge
        or edge.closed
        or edge.edge_id in route
        or edge.from_node != approach.to_node
        or edge.to_node == approach.from_node
        or (incoming, edge.edge_id) in graph.prohibited_turns
        or edge.max_width_m < 2.1
        or edge.max_height_m < 2.8
    ):
        return None
    physical_storage = int(edge.length_m * edge.lanes / QUEUED_VEHICLE_SPACE_M)
    if sample.queued_vehicles + sample.arrivals_upper + sample.diversion_upper >= min(
        sample.storage_vehicles, physical_storage
    ):
        return None
    return {"edge_id": edge.edge_id, "name": edge.name, "expires_at": sample.observed_at + 10}


class AdvisoryPublisher:
    """Reconcile the current plan atomically under the dispatch runtime's planner lock."""

    def __init__(self):
        self.instance = uuid4().hex
        self.revision = 0
        self.active: dict[tuple[str, str], dict] = {}

    def publish(self, plan, graph: HCMCRoadGraph, alternatives, mission_expiry, zones):
        mid, now = plan["mission_id"], plan["as_of"]
        wanted = {}
        if (
            plan["status"] == "TRACKING"
            and plan["mode"] in {"SIMULATION", "DEMO_FIXTURE"}
            and plan["evidence_source"] == "SUMO"
        ):
            for row in plan["edges"]:
                window = row["reservation"] or row.get("advisory_window")
                if not window or window["signal_id"] not in zones:
                    continue
                expiry = min(mission_expiry, window["expires_at"])
                if expiry <= now:
                    continue
                eid = row["edge_id"]
                key = (mid, eid)
                alt = checked_alternative(
                    graph, plan["route_edges"], eid, alternatives.get(eid), now
                )
                gate = plan["inflow_gate"]
                gated_turn = None
                if (
                    gate["action"] == "DEFER_TURN"
                    and gate["signal_id"] == window["signal_id"]
                    and gate["ends_at"] > now
                ):
                    gated_turn = {
                        "from_sumo_edge": gate["from_edge"],
                        "to_sumo_edge": gate["to_edge"],
                        "expires_at": gate["ends_at"],
                    }
                wanted[key] = {
                    "mission_id": mid,
                    "route_version": plan["route_version"],
                    "zone": window["signal_id"],
                    "from_edge": eid,
                    "to_edge": row["downstream"]["to_edge"],
                    "severity": "WARNING" if row["state"] == "ACTIVE" else "NOTICE",
                    "expires_at": expiry,
                    "alternative_link": alt,
                    "gated_turn": gated_turn,
                    "message": "Có xe ưu tiên. Tuân thủ đèn tín hiệu và hướng dẫn của lực lượng chức năng.",
                }
        for key in [
            k
            for k, e in self.active.items()
            if e["expires_at"] <= now or (k[0] == mid and k not in wanted)
        ]:
            del self.active[key]
            self.revision += 1
        for key, fields in wanted.items():
            previous = self.active.get(key)
            if previous and all(previous[k] == v for k, v in fields.items()):
                continue
            self.revision += 1
            self.active[key] = fields | {"valid_from": now, "sequence": self.revision}

    def snapshot(self, zones, now, graph, gate_owner):
        for key, event in list(self.active.items()):
            if now >= event["expires_at"]:
                del self.active[key]
                self.revision += 1
                continue
            alt = event["alternative_link"]
            removed: dict[str, None] = {}
            if alt and (now >= alt["expires_at"] or graph.edges[alt["edge_id"]].closed):
                removed["alternative_link"] = None
            turn = event["gated_turn"]
            if turn and (
                now >= turn["expires_at"] or not gate_owner or gate_owner[0] != event["mission_id"]
            ):
                removed["gated_turn"] = None
            if removed:
                self.revision += 1
                self.active[key] = event | removed | {"sequence": self.revision}
        counts = Counter(
            e["alternative_link"]["edge_id"] for e in self.active.values() if e["alternative_link"]
        )
        return {
            "source": "DISPATCH_VMS",
            "mode": "SIMULATOR_MOCK",
            "instance": self.instance,
            "revision": self.revision,
            "as_of": now,
            "events": [
                (
                    e | {"alternative_link": None}
                    if e["alternative_link"] and counts[e["alternative_link"]["edge_id"]] > 1
                    else e
                )
                for e in self.active.values()
                if e["zone"] in zones and e["valid_from"] <= now
            ],
        }
