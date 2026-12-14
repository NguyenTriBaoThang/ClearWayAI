# ClearWayAI - SUMO / TraCI Simulation Adapter (`simulation/traci`)

Đọc vị trí và pha tại cùng giây SUMO. Khi phát lại, giữ riêng đồng hồ video và đồng hồ mô phỏng. [Hướng dẫn V2](../../docs/v2/T107-operator.md)

Kiểm tra từ gốc dự án trong môi trường phát triển đã cài phụ thuộc.

```bash
python -m pytest -o addopts= -q --import-mode=importlib tests/test_traci_adapter_and_replay.py
```

## V2 scope

The [T84 player](../../docs/v2/T84-operator.md) reads recorded frames and requires no TraCI connection. [T83](../../docs/v2/task-reports/T83.md) runs local SUMO subprocesses and compares their traffic-light logs against reviewed programs.

> **Microscopic Traffic Simulation Adapter, State Extraction, Replay Controller, and Telemetry Exporter**

---

## 1. Overview & Architecture

The `simulation/traci` module provides the real-time simulation bridge between the microscopic traffic environment and the ClearWayAI digital twin ecosystem. It handles simulation stepping, state extraction, atomic telemetry serialization, and deterministic recording/replay.

```mermaid
flowchart TD
    Config["SUMO Config (.sumocfg)<br/>Route Files (.rou.xml)"] --> Mgr["SimulationManager"]
    
    subgraph Execution_Engine ["Dual Simulation Engine"]
        Native["Native Eclipse SUMO TraCI<br/>(when sumo binary in PATH)"]
        Synthetic["SyntheticCorridorEngine<br/>(deterministic headless fallback)"]
    end
    
    Mgr --> Execution_Engine
    Execution_Engine --> Col["TelemetryCollector"]
    
    Col --> Snap["TelemetrySnapshotSchema<br/>(provenance: SUMO_SIMULATED)"]
    
    Snap --> WS["FastAPI WebSocket Stream<br/>(/ws/simulations/{id})"]
    Snap --> Exp["SnapshotExporter (.jsonl)"]
    Exp --> Rep["ReplayController"]
    Rep --> Canvas3D["Three.js Digital Twin Canvas"]
```

---

## 2. Key Components

### 1. `SimulationManager` (`manager.py`)
- **Lifecycle API:** `start()`, `step(dt=0.1)`, `pause()`, `resume()`, `stop()`.
- **Dual Engine Architecture:**
  - Automatically detects whether the native `sumo` C++ binary is installed in system PATH.
  - When SUMO is absent, seamlessly falls back to `SyntheticCorridorEngine`, providing deterministic vehicle physics, sublane lateral filtering, and NEMA signal cycling with zero external dependencies.
- **Atomic Telemetry Output:** Emits fully typed `TelemetrySnapshotSchema` instances conforming to `apps/api/src/schemas.py`.

### 2. `TelemetryCollector` (`telemetry_collector.py`)
- Maps microscopic coordinates, heading angles, speeds, and lane IDs to 3D Cartesian coordinates.
- Aggregates signal states across the Oak–5th corridor (intersections A–D).
- Calculates real-time corridor KPIs: average speed, queue length ($m$), occupancy ($pct$), and emergency ETA ($min$).

### 3. `SnapshotExporter` (`snapshot_exporter.py`)
- Serializes telemetry snapshots into high-performance Line-Delimited JSON (`.jsonl`).
- Generates simulation run summaries (total duration, peak vehicle count, average speeds, emergency transit time).

### 4. `ReplayController` (`replay_controller.py`)
- Provides deterministic, frame-accurate playback of recorded simulation runs.
- Features: `play()`, `pause()`, `toggle()`, `seek(time_sec)`, `step_forward()`, `step_backward()`, and variable speed control ($0.5\times$, $1.0\times$, $2.0\times$, $4.0\times$).

---

[Recorded pair and time alignment](../../docs/v2/task-reports/T107.md)
