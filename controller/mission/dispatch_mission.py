"""ClearWayAI 2.0 Dispatch Mission Domain & Two-Stage State Machine (T62).

Supports coordinate-based dispatch (origin -> scene -> optional hospital),
WGS84 & operational bounds validation, authorization & idempotency guards,
two-stage leg separation (DISPATCH_TO_SCENE -> SCENE_TO_HOSPITAL),
expiry checks, and immutable audit trail.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from controller.routing.traffic_route import EdgeTraffic

STOP_RADIUS_M = 50

if sys.version_info >= (3, 11):
    from enum import StrEnum
else:
    from enum import Enum

    class StrEnum(str, Enum):
        """Python 3.10 compatibility backport for StrEnum."""

        def __str__(self) -> str:
            return str(self.value)


class DispatchMissionStatus(StrEnum):
    """V2 Dispatch Mission state machine statuses."""

    RECEIVED = "RECEIVED"
    PLANNED = "PLANNED"
    PREPARING = "PREPARING"
    READY = "READY"
    PARTIAL = "PARTIAL"
    PASSING = "PASSING"
    ON_SCENE = "ON_SCENE"
    RECOVERY = "RECOVERY"
    CLOSED = "CLOSED"
    CANCELLED = "CANCELLED"
    BLOCKED = "BLOCKED"


class MissionLeg(StrEnum):
    """Two-stage mission leg identifier."""

    DISPATCH_TO_SCENE = "DISPATCH_TO_SCENE"
    SCENE_TO_HOSPITAL = "SCENE_TO_HOSPITAL"


# Allowed state transitions
ALLOWED_DISPATCH_TRANSITIONS: dict[DispatchMissionStatus, set[DispatchMissionStatus]] = {
    DispatchMissionStatus.RECEIVED: {
        DispatchMissionStatus.PLANNED,
        DispatchMissionStatus.BLOCKED,
        DispatchMissionStatus.CANCELLED,
    },
    DispatchMissionStatus.PLANNED: {
        DispatchMissionStatus.PREPARING,
        DispatchMissionStatus.READY,
        DispatchMissionStatus.PARTIAL,
        DispatchMissionStatus.BLOCKED,
        DispatchMissionStatus.CANCELLED,
    },
    DispatchMissionStatus.PREPARING: {
        DispatchMissionStatus.READY,
        DispatchMissionStatus.PARTIAL,
        DispatchMissionStatus.BLOCKED,
        DispatchMissionStatus.CANCELLED,
    },
    DispatchMissionStatus.READY: {
        DispatchMissionStatus.PASSING,
        DispatchMissionStatus.PARTIAL,
        DispatchMissionStatus.BLOCKED,
        DispatchMissionStatus.CANCELLED,
    },
    DispatchMissionStatus.PARTIAL: {
        DispatchMissionStatus.READY,
        DispatchMissionStatus.PASSING,
        DispatchMissionStatus.BLOCKED,
        DispatchMissionStatus.CANCELLED,
    },
    DispatchMissionStatus.PASSING: {
        DispatchMissionStatus.ON_SCENE,
        DispatchMissionStatus.READY,
        DispatchMissionStatus.PARTIAL,
        DispatchMissionStatus.RECOVERY,
        DispatchMissionStatus.BLOCKED,
        DispatchMissionStatus.CANCELLED,
    },
    DispatchMissionStatus.ON_SCENE: {
        DispatchMissionStatus.PLANNED,
        DispatchMissionStatus.PREPARING,
        DispatchMissionStatus.RECOVERY,
        DispatchMissionStatus.CLOSED,
        DispatchMissionStatus.BLOCKED,
        DispatchMissionStatus.CANCELLED,
    },
    DispatchMissionStatus.RECOVERY: {
        DispatchMissionStatus.CLOSED,
        DispatchMissionStatus.CANCELLED,
    },
    DispatchMissionStatus.BLOCKED: {
        DispatchMissionStatus.PLANNED,
        DispatchMissionStatus.PREPARING,
        DispatchMissionStatus.CANCELLED,
        DispatchMissionStatus.CLOSED,
    },
    DispatchMissionStatus.CLOSED: set(),
    DispatchMissionStatus.CANCELLED: set(),
}

# Authorized emergency vehicle registry for sandbox/demo dispatch
AUTHORIZED_DISPATCH_VEHICLES: set[str] = {
    "AMB-339",
    "AMB-115",
    "AMB-101",
    "FIRE-01",
    "FIRE-114",
    "POL-01",
}

# Vietnam / HCMC operational bounding box for demo coordinates
VN_LAT_MIN, VN_LAT_MAX = 8.0, 24.0
VN_LON_MIN, VN_LON_MAX = 102.0, 110.0


class DispatchValidationError(ValueError):
    """Raised when coordinates or mission parameters fail validation."""


class DispatchPermissionError(PermissionError):
    """Raised when an unauthorized vehicle or client attempts privileged dispatch."""


class DispatchConflictError(RuntimeError):
    """Raised on idempotency key mismatch or invalid state transition."""


class DispatchNotFoundError(KeyError):
    """Raised when a mission_id does not exist."""


class DispatchExpiredError(RuntimeError):
    """Raised when operating on an expired mission."""


@dataclass
class GeoCoordinate:
    """Validated WGS84 geographic coordinate."""

    lat: float
    lon: float
    label: str = ""

    def __post_init__(self) -> None:
        validate_wgs84_coordinate(self.lat, self.lon)

    def to_dict(self) -> dict[str, Any]:
        return {"lat": round(self.lat, 6), "lon": round(self.lon, 6), "label": self.label}


def validate_wgs84_coordinate(
    lat: float, lon: float, enforce_vn_bounds: bool = True
) -> tuple[float, float]:
    """Validate WGS84 ranges, detect swapped (lon, lat) order, and check operational bounds."""
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
        # Check if user accidentally swapped lon and lat (e.g. lat=106.6, lon=10.7)
        if (-180.0 <= lat <= 180.0) and (-90.0 <= lon <= 90.0):
            raise DispatchValidationError(
                f"Coordinate order appears swapped (received lat={lat}, lon={lon}); expected (lat, lon)."
            )
        raise DispatchValidationError(f"Coordinates out of WGS84 range: lat={lat}, lon={lon}.")

    if enforce_vn_bounds:
        # Detect swapped VN coordinates where lat looks like lon (~106) and lon looks like lat (~10)
        if (VN_LON_MIN <= lat <= VN_LON_MAX) and (VN_LAT_MIN <= lon <= VN_LAT_MAX):
            raise DispatchValidationError(
                f"Coordinate order swapped for Vietnam bounds (lat={lat}, lon={lon}); pass lat first, lon second."
            )
        if not (VN_LAT_MIN <= lat <= VN_LAT_MAX and VN_LON_MIN <= lon <= VN_LON_MAX):
            raise DispatchValidationError(
                f"Coordinates ({lat}, {lon}) outside supported operational bounds "
                f"lat=[{VN_LAT_MIN}, {VN_LAT_MAX}], lon=[{VN_LON_MIN}, {VN_LON_MAX}]."
            )

    return lat, lon


@dataclass
class MissionAuditEvent:
    """Immutable audit record for V2 mission lifecycle events."""

    timestamp: float
    actor: str
    event_type: str
    from_status: str | None
    to_status: str
    leg: str
    reason: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SimulatedGPSPoint:
    """Latest simulated or authorized GPS telemetry point."""

    lat: float
    lon: float
    speed_kmh: float
    heading_deg: float
    timestamp: float
    source: str = "SIMULATED_GPS"
    mode: str = "SIMULATION"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DispatchMissionV2:
    """ClearWayAI V2 Two-Stage Coordinate Dispatch Mission."""

    mission_id: str
    vehicle_id: str
    origin: GeoCoordinate
    scene: GeoCoordinate
    hospital: GeoCoordinate | None = None
    status: DispatchMissionStatus = DispatchMissionStatus.RECEIVED
    current_leg: MissionLeg = MissionLeg.DISPATCH_TO_SCENE
    route_version: int = 1
    mode: str = "SIMULATION"
    source: str = "SIMULATED_DISPATCH"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    expires_at: float = field(default_factory=lambda: time.time() + 3600.0)
    patient_picked_up: bool = False
    real_actuator_permitted: bool = False  # Strictly False
    idempotency_key: str | None = None
    payload_hash: str = ""
    current_gps: SimulatedGPSPoint | None = None
    audit_trail: list[MissionAuditEvent] = field(default_factory=list)
    hospital_unavailable: bool = False
    unavailable_nodes: set[str] = field(default_factory=set)
    traffic: dict[str, EdgeTraffic] = field(default_factory=dict)
    # Durable progress only. Evidence, signal grants and approvals are boot-local.
    checkpoint_route: str | None = None
    last_event_seq: int = 0
    passed_edges: set[str] = field(default_factory=set)
    reconciled_at: float = 0.0

    def stop_check(self, target: GeoCoordinate, now: float) -> str:
        from controller.routing.gis_router import haversine_meters

        gps = self.current_gps
        if not gps or gps.source != "SIMULATED_GPS" or not 0 <= now - gps.timestamp < 15:
            return "GPS_STALE"
        if haversine_meters(gps.lat, gps.lon, target.lat, target.lon) > STOP_RADIUS_M:
            return "OUTSIDE"
        return "STOPPED" if gps.speed_kmh == 0 else "MOVING"

    def inactive_leg_reason(self, now: float) -> str | None:
        if self.expires_at <= now:
            return "MISSION_EXPIRED"
        if self.status in {
            DispatchMissionStatus.CANCELLED,
            DispatchMissionStatus.CLOSED,
            DispatchMissionStatus.RECOVERY,
            DispatchMissionStatus.BLOCKED,
            DispatchMissionStatus.ON_SCENE,
        }:
            return self.status.value
        if self.hospital_unavailable and self.current_leg == MissionLeg.SCENE_TO_HOSPITAL:
            return "HOSPITAL_UNAVAILABLE"
        return None

    @property
    def is_expired(self) -> bool:
        return time.time() > self.expires_at and self.status not in (
            DispatchMissionStatus.CLOSED,
            DispatchMissionStatus.CANCELLED,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "mission_id": self.mission_id,
            "vehicle_id": self.vehicle_id,
            "origin": self.origin.to_dict(),
            "scene": self.scene.to_dict(),
            "hospital": self.hospital.to_dict() if self.hospital else None,
            "status": str(self.status),
            "current_leg": str(self.current_leg),
            "route_version": self.route_version,
            "mode": self.mode,
            "source": self.source,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "expires_at": self.expires_at,
            "is_expired": self.is_expired,
            "patient_picked_up": self.patient_picked_up,
            "hospital_unavailable": self.hospital_unavailable,
            "real_actuator_permitted": False,
            "idempotency_key": self.idempotency_key,
            "current_gps": self.current_gps.to_dict() if self.current_gps else None,
            "audit_trail": [e.to_dict() for e in self.audit_trail],
        }


class DispatchMissionManagerV2:
    """In-memory manager for V2 two-stage dispatch missions with idempotency & audit."""

    def __init__(self) -> None:
        self._missions: dict[str, DispatchMissionV2] = {}
        self._idempotency_index: dict[str, str] = {}

    @staticmethod
    def _compute_payload_hash(
        vehicle_id: str,
        origin: GeoCoordinate,
        scene: GeoCoordinate,
        hospital: GeoCoordinate | None,
    ) -> str:
        raw = json.dumps(
            {
                "vehicle_id": vehicle_id,
                "origin": origin.to_dict(),
                "scene": scene.to_dict(),
                "hospital": hospital.to_dict() if hospital else None,
            },
            sort_keys=True,
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def create_mission(
        self,
        vehicle_id: str,
        origin: GeoCoordinate,
        scene: GeoCoordinate,
        hospital: GeoCoordinate | None = None,
        mode: str = "SIMULATION",
        source: str = "SIMULATED_DISPATCH",
        ttl_sec: float = 3600.0,
        idempotency_key: str | None = None,
        grant_real_priority: bool = False,
        actor: str = "operator",
    ) -> tuple[DispatchMissionV2, bool]:
        """Create a V2 dispatch mission. Returns (mission, created_new)."""
        if grant_real_priority:
            raise DispatchPermissionError(
                "Clients cannot grant real public infrastructure priority; real actuator is forbidden."
            )

        if vehicle_id not in AUTHORIZED_DISPATCH_VEHICLES:
            raise DispatchPermissionError(
                f"Vehicle '{vehicle_id}' is not authorized for priority dispatch."
            )

        if mode not in {"SIMULATION", "DEMO_FIXTURE"} or source != "SIMULATED_DISPATCH":
            raise DispatchPermissionError(
                "A demo mission requires a simulated dispatch source and mode"
            )
        if not math.isfinite(ttl_sec) or ttl_sec <= 0:
            raise DispatchValidationError("ttl_sec must be strictly positive.")

        payload_hash = self._compute_payload_hash(vehicle_id, origin, scene, hospital)

        if idempotency_key and idempotency_key in self._idempotency_index:
            existing_id = self._idempotency_index[idempotency_key]
            existing = self._missions[existing_id]
            if existing.payload_hash != payload_hash or existing.mode != mode:
                raise DispatchConflictError(
                    f"Idempotency key '{idempotency_key}' already used with a different payload."
                )
            return existing, False

        now = time.time()
        mission_id = f"disp-{uuid.uuid4().hex[:8]}"
        mission = DispatchMissionV2(
            mission_id=mission_id,
            vehicle_id=vehicle_id,
            origin=origin,
            scene=scene,
            hospital=hospital,
            status=DispatchMissionStatus.RECEIVED,
            current_leg=MissionLeg.DISPATCH_TO_SCENE,
            mode=mode,
            source=source,
            created_at=now,
            updated_at=now,
            expires_at=now + ttl_sec,
            idempotency_key=idempotency_key,
            payload_hash=payload_hash,
            current_gps=SimulatedGPSPoint(
                lat=origin.lat,
                lon=origin.lon,
                speed_kmh=0.0,
                heading_deg=0.0,
                timestamp=now,
                source=source,
                mode=mode,
            ),
            audit_trail=[
                MissionAuditEvent(
                    timestamp=now,
                    actor=actor,
                    event_type="MISSION_CREATED",
                    from_status=None,
                    to_status=str(DispatchMissionStatus.RECEIVED),
                    leg=str(MissionLeg.DISPATCH_TO_SCENE),
                    reason="Initial coordinate dispatch received (Stage 1: DISPATCH_TO_SCENE)",
                )
            ],
        )

        self._missions[mission_id] = mission
        if idempotency_key:
            self._idempotency_index[idempotency_key] = mission_id
        return mission, True

    def get_mission(self, mission_id: str) -> DispatchMissionV2:
        mission = self._missions.get(mission_id)
        if not mission:
            raise DispatchNotFoundError(f"Mission '{mission_id}' not found.")
        return mission

    def list_missions(self) -> list[DispatchMissionV2]:
        return list(self._missions.values())

    def _assert_not_expired(self, mission: DispatchMissionV2) -> None:
        if mission.is_expired:
            now = time.time()
            prev = str(mission.status)
            mission.status = DispatchMissionStatus.BLOCKED
            mission.updated_at = now
            mission.audit_trail.append(
                MissionAuditEvent(
                    timestamp=now,
                    actor="system_watchdog",
                    event_type="MISSION_EXPIRED",
                    from_status=prev,
                    to_status=str(DispatchMissionStatus.BLOCKED),
                    leg=str(mission.current_leg),
                    reason="Mission TTL expired before completion.",
                )
            )
            raise DispatchExpiredError(f"Mission '{mission.mission_id}' has expired.")

    def transition_status(
        self,
        mission_id: str,
        target_status: DispatchMissionStatus,
        actor: str = "operator",
        reason: str = "",
    ) -> DispatchMissionV2:
        """Transition mission through validated state machine."""
        mission = self.get_mission(mission_id)
        self._assert_not_expired(mission)

        allowed = ALLOWED_DISPATCH_TRANSITIONS.get(mission.status, set())
        if target_status not in allowed:
            raise DispatchConflictError(
                f"Invalid state transition {mission.status.value} -> {target_status.value}."
            )

        now = time.time()
        prev = str(mission.status)
        if mission.status == DispatchMissionStatus.ON_SCENE and (
            target_status in {DispatchMissionStatus.PLANNED, DispatchMissionStatus.PREPARING}
            or (
                mission.hospital
                and target_status in {DispatchMissionStatus.RECOVERY, DispatchMissionStatus.CLOSED}
            )
        ):
            raise DispatchConflictError("Confirm pickup or cancel the transport mission")
        if mission.hospital_unavailable and target_status != DispatchMissionStatus.CANCELLED:
            raise DispatchConflictError("Select a replacement hospital first")
        if mission.status == DispatchMissionStatus.PASSING and target_status in {
            DispatchMissionStatus.ON_SCENE,
            DispatchMissionStatus.RECOVERY,
        }:
            if (target_status == DispatchMissionStatus.ON_SCENE) != (
                mission.current_leg == MissionLeg.DISPATCH_TO_SCENE
            ):
                raise DispatchConflictError("Arrival does not match the current leg")
            target = (
                mission.scene
                if mission.current_leg == MissionLeg.DISPATCH_TO_SCENE
                else mission.hospital
            )
            if not target or mission.stop_check(target, now) != "STOPPED":
                raise DispatchConflictError(
                    "A fresh arrival fix is required to release the remaining leg"
                )
        mission.status = target_status
        mission.updated_at = now
        mission.audit_trail.append(
            MissionAuditEvent(
                timestamp=now,
                actor=actor,
                event_type="STATUS_TRANSITION",
                from_status=prev,
                to_status=str(target_status),
                leg=str(mission.current_leg),
                reason=reason or f"Transitioned to {target_status.value}",
            )
        )
        return mission

    def confirm_patient_pickup(
        self,
        mission_id: str,
        operator_id: str,
        hospital: GeoCoordinate | None = None,
    ) -> DispatchMissionV2:
        """Operator confirms patient pickup at scene and initiates Stage 2 (SCENE_TO_HOSPITAL)."""
        mission = self.get_mission(mission_id)
        self._assert_not_expired(mission)

        if mission.current_leg != MissionLeg.DISPATCH_TO_SCENE:
            raise DispatchConflictError("Mission is already in Stage 2 (SCENE_TO_HOSPITAL).")

        if mission.status != DispatchMissionStatus.ON_SCENE:
            raise DispatchConflictError(
                f"Cannot confirm patient pickup while status is {mission.status.value}; expected ON_SCENE."
            )

        target_hospital = hospital or mission.hospital
        if target_hospital is None:
            raise DispatchValidationError(
                "Hospital coordinates are required to initiate Stage 2 (SCENE_TO_HOSPITAL)."
            )

        now = time.time()
        if mission.hospital_unavailable or mission.stop_check(mission.scene, now) != "STOPPED":
            raise DispatchConflictError(
                "Check hospital availability and a fresh stationary scene fix"
            )
        mission.hospital = target_hospital
        mission.patient_picked_up = True
        mission.current_leg = MissionLeg.SCENE_TO_HOSPITAL
        mission.route_version += 1
        prev = str(mission.status)
        mission.status = DispatchMissionStatus.PLANNED
        mission.updated_at = now
        mission.audit_trail.append(
            MissionAuditEvent(
                timestamp=now,
                actor=operator_id,
                event_type="LEG_2_INITIATED",
                from_status=prev,
                to_status=str(DispatchMissionStatus.PLANNED),
                leg=str(MissionLeg.SCENE_TO_HOSPITAL),
                reason="Operator confirmed patient pickup; Stage 2 (SCENE_TO_HOSPITAL) planned.",
                metadata={
                    "hospital": target_hospital.to_dict(),
                    "route_version": mission.route_version,
                },
            )
        )
        return mission

    def cancel_mission(
        self,
        mission_id: str,
        actor: str = "operator",
        reason: str = "Cancelled by operator",
    ) -> DispatchMissionV2:
        """Cancel an active mission unless already CLOSED or CANCELLED."""
        mission = self.get_mission(mission_id)
        if mission.status in (DispatchMissionStatus.CLOSED, DispatchMissionStatus.CANCELLED):
            raise DispatchConflictError(
                f"Cannot cancel mission in terminal status {mission.status.value}."
            )
        now = time.time()
        prev = str(mission.status)
        mission.status = DispatchMissionStatus.CANCELLED
        mission.updated_at = now
        mission.audit_trail.append(
            MissionAuditEvent(
                timestamp=now,
                actor=actor,
                event_type="MISSION_CANCELLED",
                from_status=prev,
                to_status=str(DispatchMissionStatus.CANCELLED),
                leg=str(mission.current_leg),
                reason=reason,
            )
        )
        return mission

    def update_gps(
        self,
        mission_id: str,
        lat: float,
        lon: float,
        speed_kmh: float = 0.0,
        heading_deg: float = 0.0,
        source: str = "SIMULATED_GPS",
        observed_at: float | None = None,
        *,
        strict_timestamp: bool = False,
    ) -> DispatchMissionV2:
        """Update simulated or authorized GPS telemetry on an active mission."""
        mission = self.get_mission(mission_id)
        self._assert_not_expired(mission)
        validate_wgs84_coordinate(lat, lon)

        now = time.time()
        stamp = now if observed_at is None else observed_at
        if not 0 <= stamp <= now:
            raise DispatchValidationError(
                "GPS observation time must be a valid past Unix timestamp."
            )
        if stamp < mission.reconciled_at:
            raise DispatchConflictError("GPS observation predates server recovery.")
        if (
            observed_at is not None
            and mission.current_gps
            and mission.current_gps.source != "SIMULATED_DISPATCH"
            and stamp == mission.current_gps.timestamp
        ):
            fix = mission.current_gps
            if (lat, lon, speed_kmh, heading_deg % 360.0, source) == (
                fix.lat,
                fix.lon,
                fix.speed_kmh,
                fix.heading_deg,
                fix.source,
            ):
                return mission
            # Offline counterfactuals can compare several positions on a frozen clock.
            if strict_timestamp:
                raise DispatchConflictError("Conflicting GPS observations at the same time.")
        if (
            mission.current_gps
            and (
                mission.current_gps.source == "SIMULATED_GPS"
                or (strict_timestamp and mission.current_gps.source != "SIMULATED_DISPATCH")
            )
            and stamp < mission.current_gps.timestamp
        ):
            raise DispatchConflictError("GPS observation precedes the most recent fix.")
        mission.current_gps = SimulatedGPSPoint(
            lat=lat,
            lon=lon,
            speed_kmh=max(0.0, speed_kmh),
            heading_deg=heading_deg % 360.0,
            timestamp=stamp,
            source=source,
            mode=mission.mode,
        )
        mission.updated_at = now
        mission.audit_trail.append(
            MissionAuditEvent(
                timestamp=now,
                actor="gps_stream",
                event_type="GPS_TELEMETRY",
                from_status=str(mission.status),
                to_status=str(mission.status),
                leg=str(mission.current_leg),
                reason=f"GPS update ({lat:.5f}, {lon:.5f}) @ {speed_kmh:.1f} km/h",
            )
        )
        return mission
