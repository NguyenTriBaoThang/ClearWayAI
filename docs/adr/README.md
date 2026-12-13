# Architecture Decision Records (ADRs)

## V2 scope

The [V2 architecture record](../v2/architecture.md) covers the implemented dispatch state machine and reviewed simulation path. [Deployment modes](../v2/safety.md) document remaining authorization and validation limits.

This directory documents the key architectural decisions made for the **ClearWayAI** platform.

| ADR | Title | Status | Date |
| :---: | :--- | :---: | :---: |
| [0001](0001-monorepo-structure.md) | Monorepo Structure with pnpm Workspaces & FastAPI | Accepted | 2026-11-22 |
| [0002](0002-data-provenance-and-simulation-mode.md) | Strict Data Provenance & Simulation-Only Safety Mode | Accepted | 2026-11-22 |
| [0003](0003-digital-twin-threejs-webgl.md) | 3D WebGL Digital Twin Implementation with Three.js | Accepted | 2026-11-23 |
| [0004](0004-independent-safety-interlock.md) | Independent Signal Safety Gateway & MMU Interlock | Accepted | 2026-11-23 |
| [0005](0005-mixed-motorcycle-sublane-model.md) | SUMO Sublane Model for Vietnamese Mixed Traffic | Accepted | 2026-11-23 |
| [0006](0006-moving-horizon-emergency-preclearance.md) | Moving-Horizon Pre-Clearance vs Fixed Pre-Emption | Accepted | 2026-11-23 |

