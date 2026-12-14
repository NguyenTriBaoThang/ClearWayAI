"""Zone-scoped, process-local publication for the simulated dispatch network."""

from __future__ import annotations

import hmac
from collections import Counter
from itertools import pairwise
from typing import Annotated
from uuid import uuid4

from pydantic import Field, StrictBool

from ai.clearance.dispatch_prediction import Record
from controller.routing.corridor_graph import QUEUED_VEHICLE_SPACE_M
from controller.routing.gis_router import HCMCRoadGraph
from controller.vms.feeder import legal_turn

Count = Annotated[int, Field(ge=0, strict=True)]

NOTICE = "Có xe ưu tiên. Tuân thủ đèn tín hiệu và hướng dẫn của lực lượng chức năng."
_ALIAS_KEY = uuid4().bytes


class AlternativeObservation(Record):
    edge_id: str
    observed_at: float
    queued_vehicles: Count
    arrivals_upper: Count
    diversion_upper: Annotated[int, Field(gt=0, strict=True)]
    storage_vehicles: Annotated[int, Field(gt=0, strict=True)]
    exit_open: StrictBool
    emergency_access_clear: StrictBool | None = None


def checked_alternative(graph, route, incoming, sample, now):
    if (
        sample is None
        or not 0 <= now - sample.observed_at < 10
        or not sample.exit_open
        or sample.emergency_access_clear is False
    ):
        return None
    edge = graph.edges.get(sample.edge_id)
    approach = graph.edges[incoming]
    if (
        not edge
        or edge.closed
        or edge.edge_id in route
        or any(edge.to_node in (graph.edges[k].from_node, graph.edges[k].to_node) for k in route)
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
        self.routes: dict[str, tuple[float, set[str]]] = {}

    def publish(self, plan, graph: HCMCRoadGraph, alternatives, mission_expiry, zones):
        mid, now = plan["mission_id"], plan["as_of"]
        wanted = {}
        protected = set(plan.get("scene_zone", {}).get("protected_edges", []))
        if plan["status"] == "TRACKING":
            self.routes[mid] = (mission_expiry, set(plan["route_edges"]) | protected)
        elif plan["status"] in {"ON_SCENE", "HOSPITAL_UNAVAILABLE"}:
            self.routes[mid] = (mission_expiry, protected)
        else:
            self.routes.pop(mid, None)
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
                review = row.get("feeder_review")
                if review and not all(
                    k in graph.edges
                    for k in (review["feeder"], review["approach"], *review["parallel"])
                ):
                    review = None
                    alt = None
                if review:
                    alt = None
                    if review["allowed"] and now < review["expires_at"]:
                        path = review["parallel"]
                        alt = {
                            "edge_id": path[0],
                            "edge_ids": path,
                            "name": " → ".join(graph.edges[k].name for k in path),
                            "expires_at": min(expiry, review["expires_at"]),
                        }
                if alt and protected.intersection(alt.get("edge_ids", [alt["edge_id"]])):
                    alt = None
                    if review:
                        review = review | {"allowed": False, "reason": "PRIORITY_ACCESS"}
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
                    **({"feeder_review": review} if review else {}),
                    "mission_id": mid,
                    "route_version": plan["route_version"],
                    "zone": window["signal_id"],
                    "from_edge": eid,
                    "to_edge": row["downstream"]["to_edge"],
                    "severity": "WARNING" if row["state"] == "ACTIVE" else "NOTICE",
                    "expires_at": expiry,
                    "alternative_link": alt,
                    "gated_turn": gated_turn,
                    "message": NOTICE,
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
            if (
                previous
                and {k: v for k, v in previous.items() if k not in {"valid_from", "sequence"}}
                == fields
            ):
                continue
            self.revision += 1
            self.active[key] = fields | {"valid_from": now, "sequence": self.revision}

    def snapshot(self, zones, now, graph, gate_owner):
        self.routes = {mid: value for mid, value in self.routes.items() if value[0] > now}
        for key, event in list(self.active.items()):
            if now >= event["expires_at"]:
                del self.active[key]
                self.revision += 1
                continue
            alt = event["alternative_link"]
            removed: dict = {}
            report = event.get("feeder_review")
            if report and now >= report["expires_at"]:
                removed["feeder_review"] = None
            if alt:
                path = alt.get("edge_ids", [alt["edge_id"]])
                approach = report["approach"] if report else event["from_edge"]
                invalid = any(
                    not legal_turn(graph.edges, graph.prohibited_turns, a, b)
                    for a, b in pairwise([approach, *path])
                )
                if report:
                    invalid = (
                        invalid
                        or not legal_turn(
                            graph.edges, graph.prohibited_turns, approach, report["feeder"]
                        )
                        or not legal_turn(
                            graph.edges, graph.prohibited_turns, report["feeder"], event["to_edge"]
                        )
                    )
                if now >= alt["expires_at"] or invalid:
                    removed["alternative_link"] = None
                    if report and now < report["expires_at"]:
                        removed["feeder_review"] = report | {
                            "allowed": False,
                            "reason": "ILLEGAL_PATH",
                        }
            turn = event["gated_turn"]
            if turn and (
                now >= turn["expires_at"] or not gate_owner or gate_owner[0] != event["mission_id"]
            ):
                removed["gated_turn"] = None
            if removed:
                self.revision += 1
                self.active[key] = event | removed | {"sequence": self.revision}

        def links(e):
            alt = e["alternative_link"]
            return alt.get("edge_ids", [alt["edge_id"]]) if alt else []

        counts = Counter(k for e in self.active.values() for k in links(e))

        def visible(e):
            ids = links(e)
            reason = None
            if any(counts[k] > 1 for k in ids):
                reason = "CAPACITY_SHARED"
            if any(
                set(ids).intersection(route)
                for mid, (_, route) in self.routes.items()
                if mid != e["mission_id"]
            ):
                reason = "PRIORITY_ACCESS"
            if not reason:
                return e
            event = e | {"alternative_link": None}
            if e.get("feeder_review"):
                event["feeder_review"] = e["feeder_review"] | {"allowed": False, "reason": reason}
            return event

        return {
            "source": "DISPATCH_VMS",
            "mode": "SIMULATOR_MOCK",
            "instance": self.instance,
            "revision": self.revision,
            "as_of": now,
            "events": [
                visible(e)
                for e in self.active.values()
                if e["zone"] in zones and e["valid_from"] <= now
            ],
        }


def citizen_snapshot(packet: dict) -> dict:
    """Allow only road segments and current advice, with a publisher-scoped alias."""
    events = []
    for item in packet["events"]:
        subject = f"{packet['instance']}:{item['mission_id']}".encode()
        alias = hmac.digest(_ALIAS_KEY, subject, "sha256").hex()[:16]
        link = item["alternative_link"]
        public_link = None
        if link and link["expires_at"] > packet["as_of"]:
            public_link = {
                k: link[k] for k in ("edge_id", "edge_ids", "name", "expires_at") if k in link
            }
        events.append(
            {
                **{
                    key: item[key]
                    for key in (
                        "sequence",
                        "route_version",
                        "zone",
                        "from_edge",
                        "to_edge",
                        "severity",
                        "valid_from",
                        "expires_at",
                    )
                },
                "mission_id": alias,
                "message": NOTICE,
                "gated_turn": None,
                "alternative_link": public_link,
            }
        )
    return {key: packet[key] for key in ("source", "mode", "instance", "revision", "as_of")} | {
        "events": events
    }


def demo_snapshot(graph: HCMCRoadGraph, now: float) -> dict:
    """Private one-shot example for a browser, using synthetic capacity observations."""
    incoming, outgoing = "e_3t2_1", "e_3t2_2"
    sample = AlternativeObservation(
        edge_id="e_conn_caothang_hv",
        observed_at=now,
        queued_vehicles=5,
        arrivals_upper=3,
        diversion_upper=4,
        storage_vehicles=40,
        exit_open=True,
        emergency_access_clear=True,
    )
    link = checked_alternative(graph, [incoming, outgoing], incoming, sample, now)
    return citizen_snapshot(
        {
            "mode": "SIMULATOR_MOCK",
            "source": "CITIZEN_DEMO",
            "instance": uuid4().hex,
            "revision": 1,
            "as_of": now,
            "events": [
                {
                    "mission_id": "local",
                    "zone": "node_b",
                    "route_version": 1,
                    "sequence": 1,
                    "severity": "NOTICE",
                    "valid_from": now,
                    "expires_at": now + 30,
                    "from_edge": incoming,
                    "to_edge": outgoing,
                    "alternative_link": link,
                }
            ],
        }
    )
