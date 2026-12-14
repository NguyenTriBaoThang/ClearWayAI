# ClearWayAI Shared Domain Types (`packages/shared`)

Biên dịch kiểu TypeScript với `npm --prefix packages/shared run build`. Kiểm tra hợp đồng REST riêng bằng OpenAPI. [Hướng dẫn V2](../../docs/v2/api.md)

Kiểm tra từ gốc dự án trong môi trường phát triển đã cài phụ thuộc.

```bash
python -m pytest -o addopts= -q --import-mode=importlib tests/test_v2_release_docs.py
```

## V2 scope

The [T87 contract](../../docs/v2/contracts.md) exposes `ReviewRecord` and `readReviewRecord` from this package. The read-only projection keeps the seven V1/V2 record kinds separate. Build with `npm --prefix packages/shared run build` from the root.

The JSON schemas in this package document the shared V1 payloads. The V2 console uses the [FastAPI contract](../../docs/v2/api.md) and the [browser protocol](../../apps/web/src/features/dispatch/protocol.ts). Run `python -m pytest tests/test_system_spec_and_schemas.py tests/test_v2_release_docs.py` from the root.

Shared TypeScript domain interfaces, enums, and data transfer objects (DTOs) utilized across `apps/web`, `docs-site`, and future client libraries.

---

## 1. Directory Structure

```
packages/shared/
├── src/
│   ├── index.ts            # Entrypoint exporting all types
│   └── types.ts            # Core domain models and provenance types
├── package.json
├── tsconfig.json
└── README.md
```

---

## 2. Exported Core Types

- `SystemStatus`: Operational mode, safety parameters, module status, and timestamp.
- `OperationalMode`: `'SIMULATION' | 'OFFLINE_VIDEO' | 'SHADOW_ADVISORY' | 'AUTHORIZED_PILOT'`.
- `DataProvenance`: `'DEMO_FIXTURE' | 'SUMO_SIMULATED' | 'OFFLINE_VIDEO' | 'SHADOW_ADVISORY' | 'LIVE_CONNECTED'`.
- `VehicleState`: Spatial position, heading, velocity, vehicle class, and priority mission metadata.
- `SignalState`: Approach split timing (Red, Yellow, Green, Cycle, Split) and phase countdowns.
- `HardwareStatus`: RSU, OBU, Edge controller, latency, and packet loss metrics.
- `EmergencyMission`: Ambulance/Firetruck priority route corridor declarations.

---

## 3. Building

```bash
# Build TypeScript declarations (.d.ts) and CommonJS output
npm --prefix packages/shared run build
```
