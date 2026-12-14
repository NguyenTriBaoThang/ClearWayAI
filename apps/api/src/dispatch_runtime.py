"""Shared in-process state for the V2 dispatch and routing routers."""

import time

from apps.api.src.camera_providers import SourceError
from apps.api.src.dispatch_access import simulation_control_allowed
from controller.mission.dispatch_mission import DispatchMissionManagerV2, DispatchMissionV2
from controller.routing.gis_router import HCMCRoadGraph, RouteReservationManager
from controller.scheduler.dispatch_planner import DispatchPlanner, PlanEvent
from controller.vms.feeder import blocked_edges
from controller.vms.vms_manager import vms_manager

hcmc_graph = HCMCRoadGraph()
reservation_manager = RouteReservationManager(hcmc_graph)
dispatch_manager_v2 = DispatchMissionManagerV2()
planner = DispatchPlanner(hcmc_graph)


def camera_read(camera_id: str):
    from apps.api.src.routers.cameras import camera_catalog

    stream = camera_catalog().streams.get(camera_id)
    if stream is None:
        return None
    try:
        return stream.observe(False)[0]
    except SourceError:
        return None


def refresh_plan(mission: DispatchMissionV2, event: PlanEvent | None = None) -> dict:
    with planner.lock:
        now = time.time()
        if mission.inactive_leg_reason(now):
            reservation_manager.release_reservation(mission.mission_id)
        reservation = reservation_manager.get_reservation(mission.mission_id)
        plan = planner.refresh(
            mission,
            reservation,
            now,
            event,
            camera_read,
            control_enabled=simulation_control_allowed(),
        )
        accepted = planner.plans[mission.mission_id].event
        blocked = blocked_edges(hcmc_graph, reservation, plan["route_id"], now)
        vms_manager.network.publish(
            plan,
            hcmc_graph,
            {
                k: v
                for k, v in accepted.advisory_alternatives.items()
                if k not in accepted.feeder_studies and v.edge_id not in blocked
            }
            if accepted
            else {},
            mission.expires_at,
            vms_manager.gantries,
        )
        return plan
