"""Read-only V1/V2 projections for the T87 review contract. No actuator payloads."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

Text = Annotated[str, Field(min_length=1, pattern=r"\S")]
Unsigned = Annotated[float, Field(ge=0)]
Counter = Annotated[int, Field(ge=0, le=2**53 - 1)]
Mode = Literal["DEMO_FIXTURE", "SUMO_SIMULATED", "OFFLINE_VIDEO", "SIMULATION", "SIMULATOR_MOCK"]


class Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Point(Record):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class Header(Record):
    version: Literal[1]
    source: Text
    source_mode: Mode
    clock: Literal["unix", "simulation", "media"]
    timestamp_s: Unsigned


class Mission(Header):
    kind: Literal["Mission"]
    mission_id: Text
    vehicle_id: Text
    status: Text
    origin: Point | None
    scene: Point | None
    hospital: Point | None
    eta_hospital_s: Unsigned | None


class Route(Header):
    kind: Literal["Route"]
    route_id: Text | None
    route_version: Counter | None
    edge_ids: list[Text]
    intersection_ids: list[Text]
    geometry: list[list[Point]]
    distance_m: Unsigned | None
    eta_s: Unsigned | None


class Observation(Header):
    kind: Literal["Observation"]
    queue_m: Unsigned | None
    speed_mps: Unsigned | None
    occupancy_ratio: Annotated[float, Field(ge=0, le=1)] | None


class SignalPlan(Header):
    kind: Literal["SignalPlan"]
    status: Text
    mission_id: Text | None
    route_id: Text | None
    route_version: Counter | None
    active_nodes: list[Text]
    route_edges: list[Text]


class Readiness(Header):
    kind: Literal["Readiness"]
    state: Literal["UNKNOWN", "NOT_READY", "PREPARING", "READY", "PARTIAL", "BLOCKED", "RELEASED"]
    valid_until_s: Unsigned | None

    @model_validator(mode="after")
    def check_lease(self):
        if self.state == "READY" and (
            self.valid_until_s is None or self.valid_until_s <= self.timestamp_s
        ):
            raise ValueError("Missing or expired readiness lease")
        return self


class Advisory(Header):
    kind: Literal["Advisory"]
    zone: Text
    message: Text
    expires_at_s: Unsigned | None
    sequence: Counter | None

    @model_validator(mode="after")
    def check_lease(self):
        if (self.sequence is None) != (self.expires_at_s is None):
            raise ValueError("Advisory sequence and expiry must be provided together")
        if self.expires_at_s is not None and (
            self.expires_at_s <= self.timestamp_s
            or self.source != "DISPATCH_VMS"
            or self.source_mode != "SIMULATOR_MOCK"
        ):
            raise ValueError("Invalid advisory lease or source")
        return self


class Snapshot(Header):
    kind: Literal["Snapshot"]
    mission_id: Text | None
    revision: Counter | None
    sequence: Counter | None
    event: Literal["snapshot", "mission", "plan"]
    sim_time_s: Unsigned | None

    @model_validator(mode="after")
    def check_event(self):
        if self.sequence is None:
            if self.event != "snapshot" or self.revision is not None or self.sim_time_s is None:
                raise ValueError("Invalid telemetry snapshot")
        elif (
            self.source_mode != "SIMULATION"
            or self.mission_id is None
            or self.revision is None
            or self.sim_time_s is not None
            or self.sequence < 1
            or (self.event == "snapshot") != (self.sequence == 1)
        ):
            raise ValueError("Invalid dispatch snapshot")
        return self


Contract = Annotated[
    Mission | Route | Observation | SignalPlan | Readiness | Advisory | Snapshot,
    Field(discriminator="kind"),
]
CONTRACT = TypeAdapter(Contract)


def _timestamp(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if isinstance(value, datetime):
        if value.utcoffset() is None:
            raise ValueError("Timestamp requires a timezone")
        return value.timestamp()
    return value


def _point(value):
    return None if value is None else Point(lat=value["lat"], lon=value["lon"])


def _scale(value, factor):
    if value is None:
        return None
    if type(value) not in (int, float):
        raise ValueError("Expected a numeric measurement")
    return value * factor


def _geometry(geojson):
    if geojson["type"] != "FeatureCollection":
        raise ValueError("Expected GeoJSON FeatureCollection")
    lines = []
    for feature in geojson["features"]:
        line = feature["geometry"]
        if line["type"] != "LineString" or len(line["coordinates"]) < 2:
            raise ValueError("Invalid route geometry")
        lines.append([Point(lon=lon, lat=lat) for lon, lat in line["coordinates"]])
    return lines


def adapt(
    kind: str,
    row: dict,
    *,
    source=None,
    source_mode=None,
    timestamp_s=None,
    previous_sequence=0,
    mission_id=None,
) -> Contract:
    """Project one producer record. Supply missing context from its enclosing frame."""
    try:
        return _project(kind, row, source, source_mode, timestamp_s, previous_sequence, mission_id)
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError(f"Malformed {kind} record: {exc}") from exc


def _project(kind, row, source, mode, stamp, previous, expected):
    packet = kind == "Snapshot" and "data" in row
    data = row["data"] if packet else row
    if data.get("real_actuator_permitted", False) is not False:
        raise ValueError("Only read-only simulation records supported")
    native_mode = data.get("provenance")
    if "board_id" not in data:
        native_mode = data.get("mode", native_mode)
    modes = {
        m
        for m in (mode, native_mode, data.get("source_mode"), data.get("provenance"))
        if m is not None
    }
    if len(modes) != 1:
        raise ValueError("Missing or conflicting source_mode")
    mode = modes.pop()
    producer = data.get("source") or data.get("source_id") or data.get("route_source")
    if producer and source and producer != source:
        raise ValueError("Conflicting source")
    source = producer or source or data.get("intersection_id") or data.get("board_id")
    clock: Literal["unix", "simulation", "media"] = "unix"
    if kind == "Observation" and ("captured_at" in data or "media_time_s" in data):
        stamp = data.get("captured_at")
        if stamp is None:
            stamp, clock = data.get("media_time_s"), "media"
    elif not (kind == "Advisory" and "valid_from" in data and stamp is not None):
        stamp = data.get(
            "as_of", data.get("updated_at", data.get("timestamp", data.get("valid_from", stamp)))
        )
        if stamp is None and "sim_time_sec" in data:
            stamp, clock = data["sim_time_sec"], "simulation"
    header = Header(
        version=1, source=source, source_mode=mode, timestamp_s=_timestamp(stamp), clock=clock
    )
    fields = header.model_dump()
    now = header.timestamp_s
    if kind == "Mission":
        geo = "scene" in data
        if geo and (data.get("origin") is None or data["scene"] is None):
            raise ValueError("Dispatch requires both WGS84 points")
        return Mission(
            **fields,
            kind=kind,
            mission_id=data["mission_id"],
            vehicle_id=data["vehicle_id"],
            status=data["status"],
            origin=_point(data["origin"]) if geo else None,
            scene=_point(data["scene"]) if geo else None,
            hospital=_point(data.get("hospital")),
            eta_hospital_s=_scale(data.get("eta_hospital_min"), 60),
        )
    if kind == "Route":
        legacy = "corridor_intersections" in data
        return Route(
            **fields,
            kind=kind,
            route_id=None if legacy else data["route_id"],
            route_version=None if legacy else data["route_version"],
            edge_ids=[] if legacy else data["edge_ids"],
            intersection_ids=data["corridor_intersections"] if legacy else [],
            geometry=[] if legacy else _geometry(data["geojson"]),
            distance_m=data.get("distance_m"),
            eta_s=data.get("free_flow_eta_sec"),
        )
    if kind == "Observation":
        legacy = "avg_queue_m" in data
        return Observation(
            **fields,
            kind=kind,
            queue_m=data.get("avg_queue_m" if legacy else "queue_length_m"),
            speed_mps=_scale(data.get("avg_speed_kmh" if legacy else "speed_kmh"), 1 / 3.6),
            occupancy_ratio=_scale(data.get("occupancy_pct"), 0.01)
            if legacy
            else data.get("occupancy_proxy"),
        )
    if kind == "SignalPlan":
        legacy = "corridor_status" in data
        return SignalPlan(
            **fields,
            kind=kind,
            status=data["corridor_status" if legacy else "status"],
            mission_id=data["mission_id"],
            route_id=data.get("route_id"),
            route_version=data.get("route_version"),
            active_nodes=data["active_horizon_nodes"] if legacy else [],
            route_edges=[] if legacy else data["route_edges"],
        )
    if kind == "Readiness":
        # Legacy controller status alone cannot establish corridor readiness.
        state = "UNKNOWN" if "corridor_status" in data else data["state"]
        until = data.get("valid_until")
        return Readiness.model_validate(dict(fields, kind=kind, state=state, valid_until_s=until))
    if kind == "Advisory":
        legacy = "board_id" in data
        if not legacy and not data["valid_from"] <= now < data["expires_at"]:
            raise ValueError("Advisory outside validity window")
        return Advisory(
            **fields,
            kind=kind,
            zone=data["node_id" if legacy else "zone"],
            message=data["message_line_1_vi" if legacy else "message"],
            expires_at_s=None if legacy else data["expires_at"],
            sequence=None if legacy else data["sequence"],
        )
    if kind != "Snapshot":
        raise ValueError("Unknown contract kind")
    if not packet:
        if previous or expected is not None:
            raise ValueError("Legacy snapshots cannot resume a dispatch subscription")
        return Snapshot(
            **fields,
            kind=kind,
            mission_id=(data.get("active_mission") or {}).get("mission_id"),
            sequence=None,
            revision=None,
            event="snapshot",
            sim_time_s=data["sim_time_sec"],
        )
    mission = data["mission"]
    mid = mission["mission_id"]
    if (
        type(row["version"]) is not int
        or row["version"] != 1
        or mode != "SIMULATION"
        or type(previous) is not int
        or previous < 0
        or row["sequence"] != previous + 1
        or row["event"] not in ({"snapshot"} if previous == 0 else {"mission", "plan"})
        or mid != expected
        or data["revision"] != len(mission["audit_trail"])
        or data["plan"]["mission_id"] != mid
        or not isinstance(mission["audit_trail"], list)
        or data["plan"]["source"] != source
        or data["plan"]["as_of"] != now
        or mission["mode"] != mode
        or data["plan"]["mode"] != mode
    ):
        raise ValueError("Invalid subscription, revision or event sequence")
    for nested_kind, child in (("Mission", mission), ("SignalPlan", data["plan"])):
        adapt(nested_kind, child, source_mode=mode)
    return Snapshot(
        **fields,
        kind=kind,
        mission_id=mid,
        revision=data["revision"],
        sequence=row["sequence"],
        event=row["event"],
        sim_time_s=None,
    )
