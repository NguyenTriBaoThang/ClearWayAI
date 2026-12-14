# ClearWayAI Automated Testing Suite (`tests`)

Chạy kiểm tra theo phạm vi, ghi cả ca bỏ qua và cảnh báo. Báo cáo T106 là kết quả tại phiên bản đã đo. [Hướng dẫn V2](../docs/v2/readiness.md)

Kiểm tra từ gốc dự án trong môi trường phát triển đã cài phụ thuộc.

```bash
python -m pytest -o addopts= -q --import-mode=importlib tests/test_dispatch_safety_v2.py
```

## V2 scope

Run `python -m pytest --import-mode=importlib tests apps/api/tests` from the root. Build docs-site first to check generated assets. The [release checks](../docs/v2/release.md) separate replay, mocked camera ingestion, SUMO integration and operator acceptance. Inspect skips when SUMO or model runtimes are absent.

> **Comprehensive Multi-Tier Test Suites, Safety Verification Assertions, and Monorepo Quality Gates**

[![Tests: Pytest](https://img.shields.io/badge/Test%20Runner-Pytest-blue.svg)](pyproject.toml)

---

## 1. Directory Structure & Test Suite Inventory

```
tests/
├── test_api_smoke.py                 # Root API health, route enumeration, and metadata discovery
├── test_system_status.py             # System safety modes, provenance tags, and runtime flags
├── test_simulation_manager.py        # Microscopic simulation lifecycle (start, step, pause, stop)
├── test_telemetry_collector.py       # Spatial coordinate projection, queue metrics, and speed tracking
├── test_synthetic_engine.py          # Zero-dependency synthetic corridor engine and sublane filtering
├── test_replay_controller.py         # Deterministic JSONL frame-accurate replay and playback controls
├── test_yolo_detection.py            # YOLO11 perception inference, bounding boxes, and class confidence
├── test_bytetrack_tracking.py        # Trajectory association, Kalman tracking, and virtual tripwires
├── test_clearance_models.py          # Tabular (XGBoost/GBDT) and sequential (GRU) clearance inference
├── test_model_registry.py            # Model Registry catalog routing and multi-tier fail-safe fallbacks
├── test_multi_node_eta.py            # Kinematic multi-node ETA estimator across corridor Nodes A–D
├── test_preclearance_controller.py   # JIT pre-clearance trigger formulation and state transitions
├── test_moving_horizon_coordination.py# Multi-node moving-horizon green waves and spillback flushing
├── test_recovery_controller.py       # Post-clearance green debt amortization and master resync
├── test_signal_safety_gateway.py     # Deterministic MMU zero-trust interlock (INV-01 to INV-06)
├── test_vms_advisory_system.py       # Variable Message Signs 4-gantry advisory hierarchy (Task 53)
├── test_esp32_physical_testbench.py  # ESP32 C++ firmware framing, 24-ch LEDs, HW MMU & watchdog (Task 54)
├── test_demo_scenario_runner.py      # Automated 3-act demo scenario execution & timeline JSON (Task 55)
├── test_technical_documentation_sync.py # Verification of all 24 chapters in docs-site (Task 56)
├── test_all_readmes_integrity.py     # Verification of all 19 monorepo README files & links (Task 57)
├── test_release_packaging_and_deployment.py # Docker configs, release report, notes & packaging (Task 58)
├── test_ppo_reinforcement_learning.py# Gymnasium corridor env, PPO Actor-Critic & Safety Shield (Task 59)
├── test_camera_to_3d_localization.py # Camera 2D-to-3D projection, Kalman & spatial RMSE verification (Task 60)
└── README.md
```

---

## Kiểm thử mở rộng

Xem `scripts/check_all.py` để chạy các nhóm kiểm tra toàn dự án. Kiểm thử INV-01 trong [Signal Safety Gateway](test_signal_safety_gateway.py) tách biệt với thử nghiệm trình duyệt và phần cứng. [Cách đọc báo cáo QA](../docs/v2/task-reports/T106.md).
