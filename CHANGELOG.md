# Changelog

## Unreleased

- [T110](docs/v2/task-reports/T110.md) records the local release decision, per-module evidence, executable replay checksum and [remaining work by role](docs/v2/RELEASE-NOTES.md). The Windows browser test retries cleanup of locked temporary journals. Product release and field integration remain blocked.

- [T109](docs/v2/task-reports/T109.md) updates all project READMEs and the Vietnamese-first documentation portal with T107 screenshots, a user guide, technical dossier, source and clock decisions, model and dataset cards, paired T105 results, and local PR and release drafts. [Release blockers](docs/v2/readiness.md) remain open.

- Added [T108 local deployment](docs/v2/local-deployment.md) with pinned CPU dependencies, loopback-only OBSERVE, SIMULATION and REPLAY profiles, versioned synthetic SQLite fixtures, backup and restore, health probes, JSON logs and HTTP metrics. Added a reproducible standalone replay ZIP and restart checks.

- Added the [T107 integrated demo](docs/v2/task-reports/T107.md) with synchronized 3D SUMO replays, local graph ETAs, independent camera inference, mock VMS/V2X messages and four emulated ESP32 signal heads. Includes a five-minute browser recording and a Vietnamese operator checklist. Physical integration remains unverified.

- Added [T106 system QA](docs/v2/task-reports/T106.md) with local browser scenarios, accessibility results, dependency findings and rendering measurements. Fixed camera decoding, subscription filters, slow WebSocket clients and dashboard contrast. V1 file replay now accepts only JSONL filenames under `.clearway/replays/`. Release remains blocked.

- Added the [T105 paired SUMO benchmark](docs/v2/task-reports/T105.md) with frozen PPO, motorcycle demand, blocked exits, missing camera evidence, multiple EVs and separate compliance and rerouting analyses. Includes per-leg records, paired intervals and effect sizes. Field validation remains blocked.

- Added [T104 masked PPO](docs/v2/task-reports/T104.md) with audited SUMO branches, Gymnasium replay, resumable CPU training and held-out comparisons. Corrected the actor and entropy gradients in the shared NumPy trainer. The joint optimizer remains the reference controller.

- Added [T103 read-only shadow feeds](docs/v2/shadow-pilot.md), expiring grants, signed observation reads, provider health and bounded request audit. Gated legacy controller calls and simulated plan publication in OBSERVE. Field access remains BLOCKED_EXTERNAL.

- Added the [T102 camera wall](docs/v2/task-reports/T102.md) with map and route filters, bounded 1/4/9 layouts, provenance-aware history, validated ROI drafts and camera selection in the 3D viewer.

- Added the [T101 camera observation layer](docs/v2/task-reports/T101.md) to the HCMC replay. It separates local camera tracks from SUMO, falls back to ROI summaries and clears expired or obscured observations.

- Registered the [T100 HCMC scene](docs/v2/task-reports/T100.md) against four OSM junctions. Added simulated traffic lights, lane stop lines, planting, instanced GLB vehicles, distance-based detail and measured Chrome replays.

- Added [T99 area advisories](docs/v2/task-reports/T99.md) with an anonymous simulation feed, road diagram, matching 3D sign and a local RSU/OBU demo for delay, dropped packets, reordering and reconnection.

- Added [T98 dispatch recovery](docs/v2/task-reports/T98.md). The simulation API journals mission progress and sequence numbers in SQLite. A restart invalidates temporary grants and requires a fresh position. The LED emulator can latch an emergency stop across restarts.

- Added Vietnamese as the default language across the web app and offline demo. Operators can switch to English without losing the current mission or replay position.

## v0.2.0 · Proposed · 2026-12-13

- Added [T97 multi-vehicle arbitration](docs/v2/task-reports/T97.md). Operators can review bounded windows for two or three requests at node A, approve a single isolated SUMO run and compare vehicle delays. Dispatch now suppresses simultaneous READY handovers on shared nodes.

- Added [T96 scene stops and hospital changes](docs/v2/task-reports/T96.md). Dispatch checks the mock stop before pickup, protects directed access and shows travel and dwell time separately. The operator can replace an unavailable destination at the scene or in transit.

- Added [T95 feeder monitoring and diversion replay](docs/v2/task-reports/T95.md). The mock VMS checks spare capacity along the complete submitted bypass. Experiments compares network delay and side queues at five driver compliance levels.

- Added [T94 rolling gate and drain optimization](docs/v2/task-reports/T94.md) with bounded SUMO forecasts, safety checks, paired baselines and a read-only decision log in Experiments.

- Added [T93 traffic-aware route comparison](docs/v2/task-reports/T93.md), per-edge ETA ranges and signed detour review in Dispatch. Replayed a SUMO probe regression separately from the routing estimates.

- Added [T92 conformal clearance estimates](docs/v2/task-reports/T92.md), signed advisory deadlines and explanations in Dispatch. The replay declines unsupported, stale and historically censored plans. Mission control and camera permissions remain unchanged.

- Added [224 paired SUMO clearance episodes and offline training](docs/v2/task-reports/T91.md) for the discharge formula, XGBoost and GRU. Preserved censored outcomes and exported model checkpoints, preprocessing and validation/test residuals. The T71 dispatch predictor is unchanged.

- Added [T90 congestion evaluation and camera overlays](docs/v2/task-reports/T90.md). The inspector hides stale readings, explains abstention and shows sensitivity to threshold changes. Flow now requires calibrated video. Four-class field validation remains BLOCKED_EXTERNAL.

- Added [reviewed traffic splits, YOLO11s training, evaluation and TorchScript export](docs/v2/task-reports/T89.md). Verified pretrained inference on a single package example. Fine-tuning remains BLOCKED_EXTERNAL pending licensed, independently reviewed data.

- Added [camera health reporting](docs/v2/camera-source-report.md) to Dispatch and Dashboard, optional server-side Bearer credentials, grant expiry checks and a replay-only sample exporter. Field access remains BLOCKED_EXTERNAL. Restored web compilation with the shared contract reader.

- Added [read-only V1/V2 adapters](docs/v2/contracts.md), a [review of T01–T86](docs/v2/completion-matrix.md) and a JUnit progress check. Removed per-sample DataFrame construction from tabular clearance inference after two latency failures. [Regression record](docs/v2/task-reports/T87.md)

- Documented the [T86 SUMO research design](docs/v2/research-plan.md) and [conditional read-only pilot](docs/v2/field-pilot.md). Training remains prospective and field access remains BLOCKED_EXTERNAL.

- Added two-leg simulated dispatch, directed route matching, revision checks and WebSocket recovery. [Console evidence](docs/v2/task-reports/T82.md)
- Added a rights-aware camera registry, reviewed synthetic replay and metric availability states. The T69 detector missed all three labeled examples. HCMC field access remains BLOCKED_EXTERNAL. [Data and model cards](docs/v2/validation.md)
- Added movement-specific forecasting, storage checks, protected discharge, bounded feeder delays, local advisory expiry and operator handover proposals. [Operating limits](docs/v2/safety.md)
- Added an HCMC 3D replay, 270 paired SUMO outcomes with retained horizon failures, and a five-minute offline operator package. [T81](docs/v2/task-reports/T81.md) · [T83](docs/v2/task-reports/T83.md) · [T84](docs/v2/task-reports/T84.md)
- Updated the V2 documentation portal, API coverage checks, mock CI configuration and [release checklist](docs/v2/release.md). Human acceptance and publication remain pending.

## v0.1.0-mvp · Historical baseline

[Original release notes](RELEASE_NOTES_v0.1.0-mvp.md) describe the initial four-node simulator and bench design. Use the [V2 matrix](docs/v2/COMPLETION_MATRIX.md) for current verification status.
