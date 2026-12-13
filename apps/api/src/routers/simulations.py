"""Simulation Lifecycle & Step Execution Endpoints (`apps.api.src.routers.simulations`)."""

from __future__ import annotations

import threading
import time
import uuid
from functools import wraps

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status

from apps.api.src.database import SimulationRecord, db
from apps.api.src.dispatch_access import require_simulation
from apps.api.src.schemas import (
    SimulationCreateRequest,
    SimulationResponse,
    SimulationStepRequest,
    SimulationStepResponse,
)
from apps.api.src.websocket import ws_manager
from simulation.traci.manager import SCENARIOS_DIR, SimulationManager

router = APIRouter(prefix="/api/v1/simulations", tags=["Simulations"])

# Active in-memory simulation runner instances
_active_runners: dict[str, SimulationManager] = {}
_scenarios = {
    name: SCENARIOS_DIR / f"corridor_{name}.sumocfg"
    for name in (
        "free_flow",
        "normal",
        "normal_emergency",
        "peak",
        "peak_emergency",
        "spillback",
        "spillback_emergency",
    )
}
_lock = threading.Lock()


def _serialized(action):
    """Keep the in-memory runner and its SQLite counter in the same order."""

    @wraps(action)
    def synchronized(*args, **kwargs):
        with _lock:
            return action(*args, **kwargs)

    return synchronized


@router.post(
    "",
    response_model=SimulationResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_simulation)],
)
@_serialized
def create_simulation(req: SimulationCreateRequest) -> SimulationResponse:
    """Instantiate and start a new corridor simulation episode."""
    sim_id = f"sim-{uuid.uuid4().hex[:8]}"
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    scenario = req.scenario_id.removeprefix("corridor_")
    if scenario not in _scenarios:
        raise HTTPException(422, "Unknown corridor scenario")
    if not req.use_synthetic_engine:
        raise HTTPException(422, "Native SUMO is available through the isolated shadow comparison")
    runner = SimulationManager(config_path=_scenarios[scenario], step_length=0.1)
    runner.start()
    _active_runners[sim_id] = runner

    record = SimulationRecord(
        simulation_id=sim_id,
        name=req.name,
        scenario_id=req.scenario_id,
        status="RUNNING",
        started_at=now_iso,
        total_steps=0,
        emergency_events=0,
    )
    db.create_simulation(record)

    return SimulationResponse(
        simulation_id=record.simulation_id,
        name=record.name,
        scenario_id=record.scenario_id,
        status=record.status,
        started_at=record.started_at,
        stopped_at=record.stopped_at,
        total_steps=record.total_steps,
        emergency_events=record.emergency_events,
        metadata={"engine": "SyntheticCorridorEngine"},
    )


@router.get("", response_model=list[SimulationResponse])
def list_simulations() -> list[SimulationResponse]:
    """Retrieve history of all instantiated simulation episodes."""
    records = db.list_simulations()
    return [
        SimulationResponse(
            simulation_id=r.simulation_id,
            name=r.name,
            scenario_id=r.scenario_id,
            status=r.status,
            started_at=r.started_at,
            stopped_at=r.stopped_at,
            total_steps=r.total_steps,
            emergency_events=r.emergency_events,
            metadata=r.to_dict().get("metadata", {}),
        )
        for r in records
    ]


@router.get("/{simulation_id}", response_model=SimulationResponse)
def get_simulation(simulation_id: str) -> SimulationResponse:
    """Retrieve details and runtime metrics for a specific simulation episode."""
    record = db.get_simulation(simulation_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Simulation '{simulation_id}' not found.",
        )
    return SimulationResponse(
        simulation_id=record.simulation_id,
        name=record.name,
        scenario_id=record.scenario_id,
        status=record.status,
        started_at=record.started_at,
        stopped_at=record.stopped_at,
        total_steps=record.total_steps,
        emergency_events=record.emergency_events,
        metadata=record.to_dict().get("metadata", {}),
    )


@router.post(
    "/{simulation_id}/step",
    response_model=SimulationStepResponse,
    dependencies=[Depends(require_simulation)],
)
@_serialized
def step_simulation(
    simulation_id: str,
    req: SimulationStepRequest,
    background_tasks: BackgroundTasks = None,  # type: ignore[assignment]
) -> SimulationStepResponse:
    """Advance simulation episode by dt seconds."""
    record = db.get_simulation(simulation_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Simulation '{simulation_id}' not found.",
        )

    runner = _active_runners.get(simulation_id)
    if not runner or record.status != "RUNNING":
        raise HTTPException(409, "Simulation is no longer running")

    # Advance step
    snapshot = runner.step(dt=req.dt)
    sim_time = runner.get_sim_time()
    active_count = len(runner.engine.active_vehicles) if runner.engine else 0
    assert runner.engine is not None
    lights = dict(runner.engine.phases)
    curr_phase = runner.engine.current_phase
    emergency = bool(req.active_mission_id) or any(
        v["is_emergency"] for v in runner.engine.active_vehicles.values()
    )

    # Update database step counter
    new_step_count = record.total_steps + 1
    db.update_simulation_step(simulation_id, new_step_count)

    # Persist telemetry snapshot to SQLite
    db.save_snapshot(
        simulation_id=simulation_id,
        sim_time_sec=sim_time,
        timestamp=snapshot.timestamp.isoformat(),
        active_vehicles_count=active_count,
        current_phase=curr_phase,
        emergency_active=emergency,
        snapshot_json=snapshot.model_dump_json(),
    )

    # Broadcast over WebSocket stream
    if background_tasks is not None:
        background_tasks.add_task(ws_manager.broadcast_snapshot, simulation_id, snapshot)
    else:
        ws_manager.broadcast_snapshot_sync(simulation_id, snapshot)

    return SimulationStepResponse(
        simulation_id=simulation_id,
        sim_time_sec=round(sim_time, 2),
        total_steps=new_step_count,
        active_vehicles_count=active_count,
        traffic_lights=lights,
        emergency_vehicle_active=emergency,
        status="RUNNING",
    )


@router.post(
    "/{simulation_id}/stop",
    response_model=SimulationResponse,
    dependencies=[Depends(require_simulation)],
)
@_serialized
def stop_simulation(simulation_id: str) -> SimulationResponse:
    """Halt and finalize a simulation episode."""
    record = db.get_simulation(simulation_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Simulation '{simulation_id}' not found.",
        )

    runner = _active_runners.pop(simulation_id, None)
    if runner:
        runner.stop()

    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    db.stop_simulation(simulation_id, now_iso)
    record.status = "STOPPED"
    record.stopped_at = now_iso

    return SimulationResponse(
        simulation_id=record.simulation_id,
        name=record.name,
        scenario_id=record.scenario_id,
        status=record.status,
        started_at=record.started_at,
        stopped_at=record.stopped_at,
        total_steps=record.total_steps,
        emergency_events=record.emergency_events,
    )
