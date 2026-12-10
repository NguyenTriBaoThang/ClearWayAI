"""API Routers for ClearWayAI FastAPI Service."""

from apps.api.src.routers.audit import router as audit_router
from apps.api.src.routers.clearance import router as clearance_router
from apps.api.src.routers.corridor import router as corridor_router
from apps.api.src.routers.dispatch import router as dispatch_router
from apps.api.src.routers.hardware import router as hardware_router
from apps.api.src.routers.missions import router as missions_router
from apps.api.src.routers.replay import router as replay_router
from apps.api.src.routers.routing import router as routing_router
from apps.api.src.routers.simulations import router as simulations_router

__all__ = [
    "audit_router",
    "clearance_router",
    "corridor_router",
    "dispatch_router",
    "hardware_router",
    "missions_router",
    "replay_router",
    "routing_router",
    "simulations_router",
]
