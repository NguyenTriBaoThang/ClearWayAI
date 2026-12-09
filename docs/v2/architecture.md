# ClearWayAI 2.0 — Architecture, ADR V2, API/Schema Evolution & Migration Plan

> **Document:** Architecture Decision Record & V2 Upgrade Blueprint (T61)  
> **Branch:** `feature/v2-dispatch`  
> **Compatibility Guarantee:** 100% backward-compatible with V1 (`T01–T60`); all V2 capabilities are gated behind feature flags defaulting to `false`.

---

## 1. ADR-V2-001: Additive Dispatch-Driven Architecture & Feature-Flag Isolation

- **Status:** ACCEPTED
- **Context:** ClearWayAI V1 operates on a fixed 4-node linear corridor (`node_a`..`node_d`) with pre-defined simulation episodes. ClearWayAI 2.0 requires arbitrary origin→scene→hospital coordinate dispatch, GIS map matching, authorized HCMC camera ingestion, joint downstream-drain & inflow-gating control, and two-stage mission tracking.
- **Decision:**
  1. **Zero V1 Breakage:** Keep all 36 V1 endpoints (`/api/v1/simulations`, `/api/v1/missions`, `/api/v1/corridor/*`, etc.) intact.
  2. **Additive V2 Namespace & Flags:** Introduce V2 capabilities behind explicit flags in [apps/api/src/config.py](../../apps/api/src/config.py) defaulting to `false`:
     - `V2_DISPATCH_ENABLED=false`
     - `V2_GIS_ROUTING_ENABLED=false`
     - `V2_CAMERA_INGESTION_ENABLED=false`
     - `V2_ROLLING_SCHEDULER_ENABLED=false`
     - `V2_DRAIN_GATE_ENABLED=false`
     - `V2_REAL_ACTUATOR_ENABLED=false` *(hard-locked to `False` in code)*
  3. **Strict Air-Gap & Simulation-Only Safety:** All V2 plans must pass through `SignalSafetyGateway` (INV-01..06 + V2 branch/uncertainty shields). Actuation targets only SUMO/synthetic sandbox or isolated ESP32 5V LED testbench.

---

## 2. V1 vs V2 API & Schema Mapping

| Domain | V1 Contract (Existing) | V2 Contract (Additive Upgrade) | Target Task |
|---|---|---|---|
| **Mission / Dispatch** | `POST /api/v1/missions` (linear corridor mission) | `POST /api/v2/dispatch/missions` (WGS84 origin, scene, optional hospital, 2-stage state machine `RECEIVED→PLANNED→PREPARING→READY/PARTIAL→PASSING→ON_SCENE→RECOVERY→CLOSED`, idempotency, expiry) | T62, T96 |
| **GIS Routing** | Fixed 1300m `roadNetworkData.ts` | `POST /api/v2/routing/route` & `/match` (GeoJSON, steps, edge IDs, one-way/turn/dimension constraints, OSRM/local graph, soft lock + hysteresis reroute) | T63, T93 |
| **Corridor Graph** | Static 4-node list (`INT-0455..0458`) | `GET /api/v2/corridor/graph` (directed edges, feeders, exits, storage capacity, controllable flags, scene approach/exit buffer) | T64, T96 |
| **Camera & Perception** | Mock/offline detector (`ai/detection/`) | `GET /api/v2/cameras`, `GET /api/v2/cameras/{id}/observation` (`AuthorizedSnapshotProvider`, `AuthorizedVideoProvider`, `LocalReplayProvider`, `TrafficObservation` with `null` for unmeasurable metrics) | T65–T69, T88 |
| **ETA & Clearance** | `POST /api/v1/clearance/predict` | `POST /api/v2/clearance/predict-v2` (per-edge/junction ETA + lower/upper quantiles, signal-plan-conditioned clearance + uncertainty gate) | T71, T91, T92 |
| **Scheduler & Drain/Gate** | `GET /api/v1/corridor/plan` | `POST /api/v2/scheduler/plan` (`MONITORING/PREPARE/ACTIVE/RELEASE`, soft TTL reservations, downstream drain capacity + inflow gating + branch diversion guard) | T72–T75, T94–T95 |
| **Readiness & Safety** | `GET /api/v1/corridor/safety/audit` | `GET /api/v2/corridor/readiness/{mission_id}` (uncertainty-aware readiness `READY/PARTIAL/BLOCKED`, handover, V2 fault tolerance) | T77, T78, T98 |

---

## 3. Migration & Rollback Plan

### Migration Steps
1. **Phase A (T61–T64):** Branch `feature/v2-dispatch`, add V2 config flags (off), add V2 Mission domain, GIS routing, and Corridor Graph without altering V1 routers.
2. **Phase B (T65–T70):** Add Camera Registry, SSRF-safe Ingestion Adapters, ROI Calibration, Dual Snapshot/Video YOLO+ByteTrack, and Density Estimator.
3. **Phase C (T71–T78):** Add V2 Uncertainty ETA/Clearance, Rolling Scheduler, Drain-Gate Optimizer, VMS/Citizen Sandbox, Readiness, and Safety/Recovery V2.
4. **Phase D–H (T79–T110):** HCMC SUMO scenario, Live-Seeded Shadow Sim, 3D Real-Map & Command Center UI, Benchmarks, Constrained PPO, Full QA, and Release Gate.

### Rollback Strategy
- **Runtime Rollback:** Set all `V2_*_ENABLED=false` environment variables; FastAPI and Web UI immediately operate purely in verified V1 mode.
- **Git Rollback:** `git checkout main` restores exact verified V1 baseline commit `08e3693` with zero database or schema side effects (V2 tables/columns are additive).
