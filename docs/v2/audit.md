# ClearWayAI 2.0 — Baseline Repository & Module Audit (T61)

> **Audit Date:** 2026-12-10  
> **Baseline Branch:** `main` → Branched to `feature/v2-dispatch`  
> **Baseline Commit Hash:** `08e3693` (`fix(ci): correct audit_visual_fidelity_and_fps.py path in nightly workflow and align CSS breakpoint check`)  
> **Safety Mode:** `SIMULATION_ONLY = true` | Real public actuator strictly **DISABLED**.

---

## 1. Baseline Test & Verification Evidence

| Check | Command | Result | Notes |
|---|---|---|---|
| **Full Pytest Suite** | `pytest -q --import-mode=importlib tests/ apps/api/tests/` | **397 / 397 PASS** | All V1 unit, integration, API, WS, safety, and simulation tests pass. |
| **Ruff Lint & Format** | `ruff check .` & `ruff format --check .` | **PASS** | 209 Python files formatted & lint-clean. |
| **Markdown Link Check** | `python scripts/verify_markdown_links.py` | **PASS** | 58 markdown files, 0 broken relative links. |
| **Visual Fidelity Audit** | `python scripts/audit_visual_fidelity_and_fps.py` | **PASS** | All Phase B 3D WebGL & responsive CSS gates verified. |

---

## 2. Module-by-Module Classification (`verified` / `unverified` / `broken` / `missing`)

| Subsystem / Path | Actual Implementation Located | Classification | Details & V2 Gap / Blocker |
|---|---|---|---|
| **XGBoost / GBDT Clearance** | [ai/clearance/tabular_models.py](../../ai/clearance/tabular_models.py), `models/clearance/gradient_boosting.joblib` | `verified` (Synthetic) / `unverified` (Real HCMC) | Uses `sklearn.ensemble.GradientBoostingRegressor` (MAE 1.20s, $R^2=0.941$) + `model_registry.py`. Needs signal-plan-conditioned dataset & uncertainty quantiles (T71, T91, T92). |
| **GRU / LSTM Sequence** | [ai/clearance/sequence_models.py](../../ai/clearance/sequence_models.py), `models/clearance/clearance_gru.npz` | `verified` (Synthetic) / `unverified` (Real HCMC) | Pure NumPy GRU/LSTM trained on synthetic trajectories (MAE 4.73s, 0.78ms latency). Needs real video/SUMO sequence calibration (T71, T91). |
| **YOLO11s Detection** | [ai/detection/yolo_detector.py](../../ai/detection/yolo_detector.py), `train_yolo.py` | `verified` (Mock/Unit) / `unverified` (Real Video) | 7-class mixed-traffic detector + NMS + mock fallback. Lacks authorized HCMC snapshot/video weights & quality gates for rain/night/occlusion (T68, T70, T89). |
| **ByteTrack Tracking** | [ai/tracking/byte_tracker.py](../../ai/tracking/byte_tracker.py), `kalman_filter.py` | `verified` (Unit) / `unverified` (Real Video) | Kalman filter + IoU/MOT tracker works on synthetic tracks. Must be separated from single-snapshot pipeline (T68). |
| **Homography & Calibration** | [ai/calibration/homography.py](../../ai/calibration/homography.py) | `verified` (4 synthetic profiles) / `missing` (Field ROI/Pose-shift) | 4 synthetic camera profiles exist. Missing per-camera directional ROI annotation, static masks, and pose-shift detection to `UNKNOWN` (T67). |
| **Camera-to-3D Localization** | [ai/localization/camera_to_3d.py](../../ai/localization/camera_to_3d.py) | `verified` (Synthetic RMSE 0.448m) / `unverified` (Real HCMC) | Verified on synthetic corridor calibration; needs real GIS-registered HCMC road graph projection (T100, T101). |
| **RL Corridor Coordination** | [ai/rl/ppo_agent.py](../../ai/rl/ppo_agent.py), `traffic_corridor_env.py` | `verified` (NumPy Sandbox) / `unverified` (Live SUMO) | Pure-NumPy PPO on 4-node sandbox. Needs constrained PPO inside SUMO with safety shield (T104). |
| **Moving-Horizon Scheduler** | [controller/scheduler/corridor_coordinator.py](../../controller/scheduler/corridor_coordinator.py), `preclearance_controller.py` | `verified` (V1 Linear 4-Node) / `missing` (V2 GIS Rolling) | Fixed 4-node linear corridor (`node_a`..`node_d`). Missing GIS route-driven rolling scheduler, soft TTL locking, downstream drain, and inflow gating (T72–T75). |
| **Signal Safety Gateway** | [controller/safety/signal_safety_gateway.py](../../controller/safety/signal_safety_gateway.py) | `verified` (INV-01..06) | Deterministic MMU interlock verified. Needs branch/diversion guard and uncertainty gating in V2 (T78, T94, T95). |
| **VMS & V2X Sandbox** | [controller/vms/vms_manager.py](../../controller/vms/vms_manager.py) | `verified` (4 Corridor Gantries) / `missing` (Network Advisory) | 4 corridor VMS boards verified. Missing network diversion advisory & citizen app sandbox (T76, T99). |
| **ESP32 Hardware Bench** | [controller/hardware/esp32_bridge.py](../../controller/hardware/esp32_bridge.py), `hardware/firmware/clearway_esp32_firmware.ino` | `verified` (Virtual Emulator) / `unverified` (Physical USB) | `VirtualESP32Emulator` verified in CI. Physical ESP32 hardware not connected in CI (`BLOCKED_RESOURCE` for physical bench until demo T107). |
| **Backend API & WebSocket** | [apps/api/src/main.py](../../apps/api/src/main.py), 7 routers, `websocket.py` | `verified` (36 V1 routes, 10Hz WS) / `missing` (V2 Endpoints) | SQLite WAL + FastAPI verified. Missing V2 Dispatch Mission, GIS Routing, Corridor Graph, Camera Ingestion endpoints (T62–T66). |
| **3D Scene & Dashboard UI** | [apps/web/src/features/digital-twin/DigitalTwinCanvas.tsx](../../apps/web/src/features/digital-twin/DigitalTwinCanvas.tsx), `operations/` | `verified` (WebGL 60 FPS) / `missing` (V2 Map & Dispatch UI) | Three.js 3D scene + Operations Dashboard verified. Missing coordinate dispatch picker, real-map GIS layer, and multi-camera wall (T81, T82, T100–T102). |
| **SUMO Simulation** | [simulation/sumo/](../../simulation/sumo/), `traci/` | `verified` (Synthetic Fallback) / `missing` (HCMC OSM Scenario) | Synthetic 1300m 4-node fallback works without SUMO binary. Missing HCMC OSM network & live-seeded shadow simulation (T79, T80). |
| **Shared Schemas** | [packages/shared/src/types.ts](../../packages/shared/src/types.ts), `packages/shared/schemas/` | `verified` (V1) / `missing` (V2 Contracts) | Needs V2 Mission, RouteGeoJSON, CorridorGraph, TrafficObservation, PlanDecision contracts (T62–T69, T87). |
| **Docs Site** | [docs-site/](../../docs-site/) | `verified` | 24 chapters, Vite build passes cleanly. |

---

## 3. Identified Blockers & Risks

1. **External HCMC Camera Rights (`BLOCKED_EXTERNAL` risk):** `giaothong.hochiminhcity.gov.vn` public portal availability and API/HLS authorization are unverified; must audit terms and fall back to authorized replay/fixtures without bypassing auth/captcha (T65, T66).
2. **Physical Hardware (`BLOCKED_RESOURCE` in CI):** No physical ESP32 USB device or live roadside controller attached in automated test runners; hardware bridge runs via `VirtualESP32Emulator`.
3. **Real Public Actuator Prohibition:** `V2_REAL_ACTUATOR_ENABLED` must remain permanently `False` across all environments.
4. **SUMO Binary Availability:** Local/CI environments may lack `sumo`/`libsumo` binaries; V2 SUMO scenarios must preserve deterministic synthetic fallback while supporting real `sumo` when installed.
