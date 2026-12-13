# ClearWayAI 2.0 — Dependency DAG & Execution Roadmap (T61–T110)

```mermaid
flowchart TD
    T61["T61: Audit & V2 Foundation"] --> T62["T62: Dispatch Mission Domain & API"]
    T61 --> T65["T65: HCMC Camera Source Audit"]

    T62 --> T63["T63: GIS Routing & Map Matching"]
    T63 --> T64["T64: Corridor Graph & Scene Buffer"]

    T65 --> T66["T66: Camera Adapters & Ingestion"]
    T64 & T66 --> T67["T67: Camera Geo-Calibration & ROI"]
    T66 & T67 --> T68["T68: YOLO Snapshot & Video Perception"]
    T68 --> T69["T69: Density & Congestion Estimation"]
    T68 & T69 --> T70["T70: HCMC Real-Data Validation & Dataset"]

    T63 & T64 & T69 --> T71["T71: Dispatch ETA & Clearance V2"]
    T64 & T71 --> T72["T72: Dispatch Locking & Rolling Scheduler"]
    T64 & T69 & T71 --> T73["T73: Downstream Drain & Storage Model"]
    T72 & T73 --> T74["T74: Inflow Gating Controller"]
    T73 & T74 --> T75["T75: Joint Drain-Gate Optimization"]
    T72 & T75 --> T76["T76: Network Advisory & VMS"]
    T75 & T76 --> T77["T77: Corridor Readiness & Handover"]
    T72 & T77 --> T78["T78: Mission Safety, Security & Recovery V2"]

    T64 & T75 --> T79["T79: HCMC Road Network SUMO Scenario"]
    T66 & T79 --> T80["T80: Live-Seeded Shadow Simulation"]
    T64 & T79 --> T81["T81: 3D Digital Twin Real-Map Upgrade"]
    T62 & T77 & T81 --> T82["T82: Dispatch Command Center UI & Realtime Events"]

    T78 & T80 & T82 --> T83["T83: Benchmark & Ablation V2"]
    T82 & T83 --> T84["T84: Demo Package & Operator Acceptance"]
    T83 & T84 --> T85["T85: GitHub, Technical Docs & README V2"]
    T83 & T85 --> T86["T86: Advanced Learning & Field Pilot Plan"]

    T85 & T86 --> T87["T87–T110: Full Integration, Training, Multi-EV, QA & Final Release"]
```

---

## Phase Breakdown (50 Tasks: T61–T110)

- **A. Foundation & GIS (T61–T64):** Audit, V2 Dispatch Domain, GIS Routing/Map Matching, Corridor Graph & Scene Buffer.
- **B. HCMC Camera & AI (T65–T70):** Source Rights Audit, SSRF-Safe Adapters, Geo-Calibration/ROI, Snapshot vs Video Perception, Density Estimator, Real-Data Validation.
- **C. V2 Coordination & Safety (T71–T78):** Uncertainty ETA/Clearance, Rolling Scheduler, Downstream Drain, Inflow Gating, Joint Drain-Gate, Network VMS, Readiness/Handover, Safety/Recovery V2.
- **D. SUMO, 3D & Command Center (T79–T82):** HCMC SUMO Scenario, Live-Seeded Shadow Sim, 3D Real-Map Upgrade, Dispatch Command Center UI.
- **E. V2 Benchmark & Docs (T83–T86):** Benchmark & Ablation V2, Demo Package, Docs/README V2, R&D/Pilot Plan.
- **F. Experimental AI & Optimization (T87–T95):** Contract Freeze, Live Camera Health, Fine-Tune YOLO, Density Calibration, Signal-Plan Clearance Dataset, Probabilistic Uncertainty Gate, Dynamic Traffic ETA, Full Gate-Drain Shield, Branch Diversion Guard.
- **G. Multi-EV & Digital Twin (T96–T103):** Two-Stage Scene Zone, Multi-EV Conflict Arbitration, Fault Tolerance/Watchdog, Citizen Advisory & V2X Sandbox, HCMC GIS-3D Registration, Camera-to-3D Layer, Multi-Camera Command Wall, External Shadow Pilot Pack.
- **H. RL, QA, Demo & Release (T104–T110):** Constrained PPO in SUMO, Sim-to-Real Validation, Full System QA, Integrated 3D+Camera+ESP32 Demo, Deployment/Observability, Final Docs/README, Final Release Gate.
