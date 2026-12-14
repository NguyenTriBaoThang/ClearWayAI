# ClearWayAI 2.0 — Completion Matrix (T61–T110)

> V2 evidence covers local simulation, approved synthetic fixtures and replay. Field access remains BLOCKED_EXTERNAL. [Release proposal](release.md)

| Task | Title | Phase | Dependencies | Status | Evidence Report |
|---|---|---|---|---|---|
| **T61** | AUDIT & V2 UPGRADE FOUNDATION | A | T01–T60 | **PASS** | [T61.md](task-reports/T61.md) |
| **T62** | DISPATCH MISSION DOMAIN & API | A | T61 | **PASS** | [T62.md](task-reports/T62.md) |
| **T63** | GIS ROUTING & MAP MATCHING | A | T62 | **PASS** | [T63.md](task-reports/T63.md) |
| **T64** | CORRIDOR GRAPH & SCENE BUFFER | A | T63 | **PASS** | [T64.md](task-reports/T64.md) |
| **T65** | HCMC CAMERA SOURCE AUDIT & RIGHTS | B | T61 | **PASS** (audit + replay), live **BLOCKED_EXTERNAL** | [T65.md](task-reports/T65.md) |
| **T66** | CAMERA ADAPTERS & INGESTION | B | T65 | **PASS** (replay + mock HTTP), HCMC live **BLOCKED_EXTERNAL** | [T66.md](task-reports/T66.md) |
| **T67** | CAMERA GEO-CALIBRATION & ROI | B | T64, T66 | **PASS** (offline ROI and calibration tests), field coverage **UNKNOWN** | [T67.md](task-reports/T67.md) |
| **T68** | YOLO SNAPSHOT & VIDEO PERCEPTION | B | T66, T67 | **PASS** (pretrained model, replay and controlled tracking tests), HCMC live **BLOCKED_EXTERNAL** | [T68.md](task-reports/T68.md) |
| **T69** | DENSITY & CONGESTION ESTIMATION | B | T68 | **PASS** (estimator, dashboard and offline evaluation), HCMC field validation **BLOCKED_EXTERNAL** | [T69.md](task-reports/T69.md) |
| **T70** | HCMC REAL-DATA VALIDATION & DATASET | B | T68, T69 | **PASS** (pilot protocol, QA and replay evaluation), HCMC field collection and validation **BLOCKED_EXTERNAL** | [T70.md](task-reports/T70.md) |
| **T71** | DISPATCH ETA & CLEARANCE PREDICTION V2 | C | T63, T64, T69 | **PASS** (versioned ETA and SUMO phase-specific clearance), field validation **BLOCKED_EXTERNAL** | [T71.md](task-reports/T71.md) |
| **T72** | DISPATCH LOCKING & ROLLING SCHEDULER | C | T64, T71 | **PASS** (offline dispatch planner and expiring local reservations) | [T72.md](task-reports/T72.md) |
| **T73** | DOWNSTREAM DRAIN & STORAGE MODEL | C | T64, T69, T71 | **PASS** (SUMO-calibrated lane storage, admission checks and dashboard) | [T73.md](task-reports/T73.md) |
| **T74** | INFLOW GATING CONTROLLER | C | T72, T73 | **PASS** (bounded SUMO turn delay, paired backlog and feeder measurements) | [T74.md](task-reports/T74.md) |
| **T75** | JOINT DRAIN–GATE OPTIMIZATION | C | T73, T74 | **PASS** (rolling SUMO rollout search, matched baselines and timeout fallback) | [T75.md](task-reports/T75.md) |
| **T76** | NETWORK ADVISORY & VMS | C | T72, T75 | **PASS** (zone-scoped mock feed, expiring map and 3D LED advisories) | [T76.md](task-reports/T76.md) |
| **T77** | CORRIDOR READINESS & HANDOVER | C | T75, T76 | **PASS** (simulation readiness and expiring operator handover proposal) | [T77.md](task-reports/T77.md) |
| **T78** | MISSION SAFETY, SECURITY & RECOVERY V2 | C | T72, T77 | **PASS** (authenticated single-worker demo, per-link recovery and simulator fallback) | [T78.md](task-reports/T78.md) |
| **T79** | HCMC ROAD NETWORK SUMO SCENARIO | D | T64, T75 | **PASS** (four-signal OSM corridor and six reproducible SUMO cases), field calibration **BLOCKED_EXTERNAL** | [T79.md](task-reports/T79.md) |
| **T80** | LIVE-SEEDED SHADOW SIMULATION | D | T66, T69, T74, T79 | **PASS** (reviewed replay, controlled camera inputs and paired SUMO runs), live HCMC access **BLOCKED_EXTERNAL** | [T80.md](task-reports/T80.md) |
| **T81** | 3D DIGITAL TWIN REAL-MAP UPGRADE | D | T64, T77, T79, T80 | **PASS** (Three.js HCMC map, SUMO trajectories and separate ROI replay), field camera **BLOCKED_EXTERNAL** | [T81.md](task-reports/T81.md) |
| **T82** | DISPATCH COMMAND CENTER UI & REALTIME EVENTS | D | T62, T76, T77, T80, T81 | **PASS** (signed demo dispatch, WebSocket resync, two legs and recovery), field camera **BLOCKED_EXTERNAL** | [T82.md](task-reports/T82.md) |
| **T83** | BENCHMARK & ABLATION V2 | E | T74, T78, T80 | **PASS** (270 matched SUMO trials, 30 preserved horizon failures and complete extensions, paired 95% intervals) | [T83.md](task-reports/T83.md) |
| **T84** | DEMO PACKAGE & OPERATOR ACCEPTANCE | E | T81, T82, T83 | **PASS** (offline paired replay and automated operator checks, human sign-off pending) | [T84.md](task-reports/T84.md) |
| **T85** | GITHUB, TECHNICAL DOCS, ALL README V2 | E | T61–T84 | **PASS** (local documentation, schema checks and proposed review bundle) | [T85.md](task-reports/T85.md) |
| **T86** | ADVANCED LEARNING & FIELD PILOT PLAN | E | T83, T85 | **PASS** (research design and protocol only), field pilot **BLOCKED_EXTERNAL** | [T86.md](task-reports/T86.md) |
| **T87** | V1/V2 GAP REVIEW & CONTRACT FREEZE | F | T61–T86 | **PASS** (read-only contracts and [86-task review](completion-matrix.md)), historical gaps remain open | [T87.md](task-reports/T87.md) |
| **T88** | HCMC CAMERA CONNECTOR & HEALTH CHECK | F | T65, T66, T87 | **PASS** (offline replay, mock HTTP and health UI), HCMC access **BLOCKED_EXTERNAL** | [T88.md](task-reports/T88.md) |
| **T89** | MIXED TRAFFIC DATASET & YOLO11s | F | T70, T88 | **PASS** (offline checks, pretrained inference and export), field data and fine-tuning **BLOCKED_EXTERNAL** | [T89.md](task-reports/T89.md) |
| **T90** | DENSITY CALIBRATION & CONGESTION CLASSIFICATION | F | T69, T89 | **PASS** (offline comparison, abstention and UI), field calibration and four-class human labels **BLOCKED_EXTERNAL** | [T90.md](task-reports/T90.md) |
| **T91** | PLAN-CONDITIONED CLEARANCE DATASET & TRAINING | F | T71, T79, T90 | **PASS** (paired SUMO episodes, training and held-out evaluation), field validation **BLOCKED_EXTERNAL** | [T91.md](task-reports/T91.md) |
| **T92** | CONFORMAL CLEARANCE & UNCERTAINTY GATE | F | T91 | **PASS** (independent SUMO calibration, advisory deadlines, API and UI), field validation **BLOCKED_EXTERNAL** | [T92.md](task-reports/T92.md) |
| **T93** | DYNAMIC ETA & TRAFFIC-AWARE ROUTING | F | T63, T71, T92 | **PASS** (offline route replay, signed detour review, SUMO probe evaluation), field validation **BLOCKED_EXTERNAL** | [T93.md](task-reports/T93.md) |
| **T94** | ROLLING GATE–DRAIN OPTIMIZATION & SAFETY SHIELD | F | T75, T78, T92, T93 | **PASS** (54 paired SUMO runs, safety checks and decision replay), field validation **BLOCKED_EXTERNAL** | [T94.md](task-reports/T94.md) |
| **T95** | FEEDER MONITORING & DIVERSION IMPACT | F | T76, T93, T94 | **PASS** (15 SUMO runs, advisory expiry and web replay), field validation **BLOCKED_EXTERNAL** | [T95.md](task-reports/T95.md) |
| **T96** | SCENE ZONE & TWO-LEG DISPATCH | F | T62, T64, T93, T94 | **PASS** (signed simulation, protected access, hospital changes and browser E2E), field validation **BLOCKED_EXTERNAL** | [T96.md](task-reports/T96.md) |
| **T97** | MULTI-EMERGENCY MISSIONS & CONFLICT ARBITRATION | F | T78, T94, T96 | **PASS** (isolated SUMO, signed approval, concurrent handover checks), field validation **BLOCKED_EXTERNAL** | [T97.md](task-reports/T97.md) |
| **T98** | FAULT TOLERANCE, RECOVERY & WATCHDOG | G | T78, T94, T97 | **PASS** (single-worker recovery, SUMO and LED emulator), physical validation **BLOCKED_EXTERNAL** | [T98.md](task-reports/T98.md) |
| **T99** | CITIZEN ADVISORY APP & V2X SANDBOX | G | T76, T95, T96 | **PASS** (local API, mock RSU/OBU, browser and 3D VMS), physical validation **BLOCKED_EXTERNAL** | [T99.md](task-reports/T99.md) |
| **T100** | HCMC GIS–3D SCENE & ROAD GRAPH REGISTRATION | G | T79, T81, T93 | **PASS** (OSM registration, SUMO replay, GLB fleet and measured Chrome views), field validation **BLOCKED_EXTERNAL** | [T100.md](task-reports/T100.md) |
| **T101** | CAMERA-TO-3D OBSERVATION LAYER | G | T67, T68, T88, T100 | **PASS** (camera-local projection, replay, ROI fallback and browser checks), field tracks **BLOCKED_DATA**, field access **BLOCKED_EXTERNAL** | [T101.md](task-reports/T101.md) |
| **T102** | CAMERA EXPLORER & MULTI-CAMERA COMMAND WALL | G | T88, T90, T101 | **PASS** (registry, replay, mock camera wall and ROI drafts), HCMC field access **BLOCKED_EXTERNAL** | [T102.md](task-reports/T102.md) |
| **T103** | READ-ONLY EXTERNAL ADAPTERS & SHADOW PILOT | G | T88, T98, T99, T102 | **PASS** (contracts, capability checks and mock integration), field pilot **BLOCKED_EXTERNAL** | [T103.md](task-reports/T103.md) |
| **T104** | CONSTRAINED PPO IN SUMO | G | T91, T94, T97, T98 | **PASS** (CPU training, safety masks, resume and held-out comparison), joint optimizer retained | [T104.md](task-reports/T104.md) |
| **T105** | FINAL PAIRED BENCHMARK & SIM-TO-REAL VALIDATION | G | T83, T90, T91, T94, T95, T97, T104 | **PASS** (paired B0–B6 in SUMO), field comparison **BLOCKED_EXTERNAL** | [T105.md](task-reports/T105.md) |
| **T106** | FULL SYSTEM QA | G | T98, T100, T101, T102, T103, T105 | **FAIL** · E2E passed, release **BLOCKED** by open P0s, rendering and dependency findings | [T106.md](task-reports/T106.md) |
| **T107** | INTEGRATED 3D, CAMERA & ESP32 DEMO | H | T84, T96, T99, T100, T102, T106 | **PASS** offline replay and emulator · physical ESP32 and live camera **BLOCKED_EXTERNAL** | [T107.md](task-reports/T107.md) |
| **T108** | DEPLOYMENT, INSTALLER & OBSERVABILITY | H | T103, T106, T107 | **PASS** local Windows CPU profiles and portable replay · Linux runtime unverified, release **BLOCKED** | [T108.md](task-reports/T108.md) |
| **T109** | TECHNICAL DOCUMENTATION & README | H | T85, T105, T107, T108 | **PASS** local documentation and checks · release **BLOCKED** | [T109.md](task-reports/T109.md) |
| **T110** | FINAL RELEASE GATE | H | T87–T109 | **FAIL** · PRODUCT_RELEASE_READY=false · LIVE_INTEGRATION_READY=false (**BLOCKED_EXTERNAL**) | [T110.md](task-reports/T110.md) |
