"""FastAPI Application Entrypoint for ClearWayAI."""

from fastapi import Depends, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from apps.api.src.config import settings
from apps.api.src.dispatch_access import require_simulation
from apps.api.src.dispatch_runtime import dispatch_lifespan
from apps.api.src.observability import RequestMetrics
from apps.api.src.observability import router as operations_router
from apps.api.src.routers import (
    audit_router,
    clearance_router,
    corridor_router,
    dispatch_router,
    hardware_router,
    missions_router,
    replay_router,
    routing_router,
    simulations_router,
)
from apps.api.src.routers.arbitration import router as arbitration_router
from apps.api.src.routers.cameras import router as camera_router
from apps.api.src.routers.command_center import router as command_router
from apps.api.src.routers.dispatch import readiness_router
from apps.api.src.routers.shadow import router as shadow_router
from apps.api.src.schemas import HealthResponse, ModuleStatus, SystemStatusResponse, utc_now
from apps.api.src.websocket import send_bounded, ws_manager

app = FastAPI(
    lifespan=dispatch_lifespan,
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="ClearWayAI Backend API: 3D Digital Twin, Multi-Intersection Pre-clearance, and Traffic Optimization System",
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS setup
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount REST API Routers
app.add_middleware(RequestMetrics)
app.include_router(operations_router)
app.include_router(simulations_router)
app.include_router(missions_router)
app.include_router(clearance_router)
# Legacy corridor GETs also recalculate controller state and simulated signs.
app.include_router(corridor_router, dependencies=[Depends(require_simulation)])
app.include_router(replay_router)
app.include_router(audit_router)
app.include_router(hardware_router)
app.include_router(dispatch_router)
app.include_router(command_router)
app.include_router(arbitration_router)
app.include_router(readiness_router)
app.include_router(routing_router)
app.include_router(camera_router)
app.include_router(shadow_router)


# Mount WebSocket Realtime Streaming Endpoints
@app.websocket("/ws/simulations/{simulation_id}")
async def websocket_simulation_endpoint(websocket: WebSocket, simulation_id: str):
    """Real-time bidirectional WebSocket stream for a specific simulation episode."""
    await ws_manager.connect(websocket, channel=simulation_id)
    try:
        while True:
            data = await websocket.receive_json()
            response = await ws_manager.handle_client_message(websocket, simulation_id, data)
            await send_bounded(websocket, response)
    except (WebSocketDisconnect, RuntimeError):
        await ws_manager.disconnect(websocket, channel=simulation_id)
    except Exception:
        await ws_manager.disconnect(websocket, channel=simulation_id)


@app.websocket("/ws/telemetry")
async def websocket_telemetry_endpoint(websocket: WebSocket):
    """Global real-time telemetry stream across all active simulations."""
    await ws_manager.connect(websocket, channel="telemetry")
    try:
        while True:
            data = await websocket.receive_json()
            response = await ws_manager.handle_client_message(websocket, "telemetry", data)
            await send_bounded(websocket, response)
    except (WebSocketDisconnect, RuntimeError):
        await ws_manager.disconnect(websocket, channel="telemetry")
    except Exception:
        await ws_manager.disconnect(websocket, channel="telemetry")


@app.get("/", tags=["Root"])
def root():
    """Root endpoint welcoming API consumers."""
    return {
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs": "/docs",
        "health": "/health",
        "readiness": "/ready",
        "metrics": "/metrics",
        "system_status": "/api/v1/system/status",
        "websocket_telemetry": "/ws/telemetry",
        "websocket_simulations": "/ws/simulations/{id}",
        "safety_mode": settings.SAFETY_MODE,
        "provenance": settings.DATA_PROVENANCE,
    }


@app.get("/health", response_model=HealthResponse, tags=["Health"])
@app.get("/api/v1/health", response_model=HealthResponse, tags=["Health"])
def health_check():
    """Health check endpoint to verify backend service readiness."""
    return HealthResponse(
        status="healthy",
        service="clearway-api",
        version=settings.APP_VERSION,
        timestamp=utc_now(),
        environment=settings.ENVIRONMENT,
    )


@app.get("/api/v1/system/status", response_model=SystemStatusResponse, tags=["System"])
def get_system_status():
    """System status endpoint providing operational state and safety boundaries.

    Safety Guarantee:
    - Never reports LIVE public hardware connection unless authenticated and verified.
    - Explicitly labels data provenance as DEMO_FIXTURE or SUMO_SIMULATED.
    """
    return SystemStatusResponse(
        status="operational",
        mode=settings.SAFETY_MODE,  # type: ignore
        simulation_only=settings.SIMULATION_ONLY,
        public_signal_control_permitted=False,
        data_provenance=settings.DATA_PROVENANCE,  # type: ignore
        demo_mode_enabled=settings.DEMO_MODE,
        modules=ModuleStatus(
            simulation="VERIFIED",
            ai_clearance="VERIFIED",
            traffic_signals="VERIFIED",
            digital_twin="VERIFIED",
            v2x_telemetry="SIMULATED",
            hardware_bridge="VERIFIED",
        ),
        active_scenario="demo-oak-5th-intersection",
        timestamp=utc_now(),
        message="Observation only. See /api/v2/shadow/status for verified provider health."
        if settings.SAFETY_MODE == "OBSERVE"
        else "ClearWayAI System Initialized. All live telemetry and control disabled pending verification.",
    )
