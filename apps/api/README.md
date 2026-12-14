# ClearWayAI Backend API (`apps/api`)

Chạy một worker trên loopback. Đối chiếu đường dẫn V2 với OpenAPI và kiểm tra quyền ghi trước khi tạo nhiệm vụ. [Hướng dẫn V2](../../docs/v2/api.md)

Kiểm tra từ gốc dự án trong môi trường phát triển đã cài phụ thuộc.

```bash
python -m pytest -o addopts= -q --import-mode=importlib tests/test_v2_release_docs.py
```

## V2 scope

Use the [local profile launcher](../../docs/v2/local-deployment.md) for the locked CPU runtime. Check `/health` for liveness and `/ready` for the journal, monitor, safety checks and synthetic database. `/metrics` exposes aggregate HTTP counters and timing. The local launcher writes JSON request logs without raw URLs or payloads.

[T106](../../docs/v2/task-reports/T106.md) limits each WebSocket send to two seconds. Reconnect after close code 1013 to get current data. Use `node_id` and `vehicle_id` for telemetry filters. For V1 file replay, place a trusted JSONL file in `.clearway/replays/` at the repository root and send its filename alone as `log_path`. Database snapshots still take precedence.

The [T103 shadow pilot](../../docs/v2/shadow-pilot.md) exposes GET-only aggregate feeds. Inspect `/api/v2/shadow/status` locally without contacting a provider. Observation requires server mode OBSERVE, separate signed access, an approved session and scoped provider credentials. The default pilot is BLOCKED_EXTERNAL. Run `python -m pytest tests/test_shadow_pilot_v2.py` from the repository root for the offline exercise.

The [camera wall contract](../../docs/v2/api.md#camera-wall) adds optional public metadata to the registry. Set `public_lat` and `public_lon` together only for publishable coordinates. Use `public_page` for an approved HTTPS information page. Keep the acquisition URL and credentials private. Draft ROI validation leaves the reviewed calibration unchanged.

The [T101 camera layer](../../docs/v2/api.md#camera-ground-layer) adds read-only projection metadata to the existing observation response. The configured grant, frame freshness, reviewed ROI, survey quality and continuity checks still apply.

The read-only [T99 citizen feed](../../docs/v2/api.md#citizen-advisories) accepts one VMS area. Its browser demo obtains an isolated snapshot and never creates a mission. No location permission, operator key or external notification service is needed to receive a notice.

For [T98 recovery](../../docs/v2/api.md#dispatch-recovery), run one worker with FastAPI lifespan enabled. Set `CLEARWAY_DISPATCH_JOURNAL` to a stable, private path if the working directory changes. The default is `.clearway/dispatch.sqlite3`. Keep the database and its SQLite side files together. The application needs write access to this directory. Do not put real coordinates, credentials or personal information into demo fields.

For [T97 arbitration](../../docs/v2/api.md#multi-vehicle-arbitration), make both `sumo` and `netconvert` available via `SUMO_HOME/bin` or PATH. The Windows development environment also checks the local SUMO package in `.venv`. A single worker retains one signed proposal for 30 seconds. Each approved exercise uses temporary files and a separate local process. No live actuator is connected.

The [T96 console commands](../../docs/v2/api.md#mission-transitions) use the existing signed request, revision and route lock. Read `plan.scene_zone` on HTTP and WebSocket snapshots. A hospital marked unavailable stays excluded for that simulation mission. Changing the destination on scene leaves pickup pending. Never enter patient identifiers or clinical notes in a demo.

The signed dispatch plan accepts optional [feeder studies](../../docs/v2/api.md). Read `feeder_review` on the corresponding plan edge and poll `/api/v2/dispatch/advisories?zones=node_b` for locally published notices. No public VMS connection is involved.

Use [POST /api/v2/routing/compare](../../docs/v2/api.md) to replay a simulation with per-link travel times, storage and access constraints. Only signed console checks and approvals can apply these traffic scenarios to a mission.

Use [POST /api/v2/dispatch/clearance-window](../../docs/v2/api.md) to inspect the T92 simulation forecast, the decomposition of the discharge estimate, the conformal margin, and the signed preparation deadline. No mission state changes.

The [T90 observation response](../../docs/v2/api.md) exposes freshness lifetime and sensitivity to occupancy changes. Only calibrated tracked video can provide speed, queue or flow. Replay and snapshots leave those fields null.

Use [compat.adapt](src/compat.py) for the optional [T87 read-only projection](../../docs/v2/contracts.md). Pass missing producer context explicitly. Existing endpoints, authorization and database formats stay unchanged.

Run one local worker with `npm run dev:all` from the root. [V2 REST and WebSocket reference](../../docs/v2/api.md) lists the signed routes, mode checks, revision conflicts, readiness and camera permissions. The [deployment matrix](../../docs/v2/safety.md) defines the demo boundary.

FastAPI backend service responsible for serving REST API endpoints, managing simulation episodes, orchestrating emergency corridor missions, serving ML queue clearance predictions with multi-tier fail-safe fallbacks, evaluating moving-horizon multi-intersection pre-clearance, and executing MMU safety audits.

---

## 1. Directory Structure

```
apps/api/
├── src/
│   ├── __init__.py
│   ├── config.py           # Pydantic environment configuration
│   ├── database.py         # Thread-safe SQLite persistence layer (simulations, missions, signal logs, clearance, snapshots)
│   ├── schemas.py          # Complete Pydantic schemas adhering to domain contracts
│   ├── websocket.py        # Real-time WebSocket connection manager & pub/sub broadcaster
│   ├── routers/            # Modular REST API endpoints (7 Routers)
│   │   ├── __init__.py
│   │   ├── simulations.py  # Lifecycle (create, list, get, step, stop)
│   │   ├── missions.py     # Priority mission dispatch, telemetry, multi-node ETA
│   │   ├── clearance.py    # AI clearance predictions & Model Registry catalog
│   │   ├── corridor.py     # Moving-horizon coordination, JIT trigger, recovery, VMS & MMU safety audit
│   │   ├── replay.py       # Deterministic telemetry replay, snapshots querying & playback controls
│   │   ├── audit.py        # Explainable AI decision audit trails, feature attributions & summary metrics
│   │   └── hardware.py     # ESP32 miniature physical testbench integration & diagnostics
│   └── main.py             # FastAPI entrypoint, CORS, route handlers, WebSocket mounts
├── tests/
│   ├── __init__.py
│   ├── test_health.py      # Health check endpoint tests
│   ├── test_status.py      # System safety mode and provenance tests
│   ├── test_api_endpoints.py # Comprehensive endpoint lifecycle, validation & 404 tests
│   └── test_websocket_stream.py # WebSocket pub/sub, client commands, DB snapshots & replay tests
├── Dockerfile              # Production Python container image
└── README.md
```

---

## 2. API Contract Endpoints

| Category | Method | Endpoint | Description |
| :--- | :--- | :--- | :--- |
| **System** | `GET` | `/health`, `/api/v1/health` | Service health status and readiness |
| **System** | `GET` | `/api/v1/system/status` | Safety boundaries, module status, provenance |
| **Simulations** | `POST` | `/api/v1/simulations` | Create and start new corridor simulation episode |
| **Simulations** | `GET` | `/api/v1/simulations` | List historical and active simulation episodes |
| **Simulations** | `GET` | `/api/v1/simulations/{id}` | Get episode telemetry metrics and step counter |
| **Simulations** | `POST` | `/api/v1/simulations/{id}/step` | Advance episode by `dt` seconds |
| **Simulations** | `POST` | `/api/v1/simulations/{id}/stop` | Terminate and finalize simulation episode |
| **Missions** | `POST` | `/api/v1/missions` | Register and dispatch emergency vehicle priority mission |
| **Missions** | `GET` | `/api/v1/missions` | List all historical and active priority missions |
| **Missions** | `GET` | `/api/v1/missions/{id}` | Get mission spatial progress and status |
| **Missions** | `GET` | `/api/v1/missions/{id}/eta` | Compute multi-node kinematic arrival ETAs (Nodes A–D, Hospital) |
| **Missions** | `POST` | `/api/v1/missions/{id}/telemetry` | Update vehicle coordinates and velocity |
| **Clearance AI** | `POST` | `/api/v1/clearance/predict` | Predict queue shockwave clearance duration via ML champion |
| **Clearance AI** | `GET` | `/api/v1/clearance/registry` | Query Model Registry catalog and fallback hierarchy |
| **Corridor & VMS** | `GET` | `/api/v1/corridor/plan` | Query real-time moving-horizon coordination plan |
| **Corridor & VMS** | `POST` | `/api/v1/corridor/preclearance/evaluate` | Evaluate JIT trigger $\Delta t_{\text{trigger}}$ for intersection |
| **Corridor & VMS** | `POST` | `/api/v1/corridor/recovery/initiate` | Initiate multi-cycle smooth post-clearance recovery |
| **Corridor & VMS** | `GET` | `/api/v1/corridor/safety/audit` | Execute hardware-level MMU zero-trust safety audit |
| **Corridor & VMS** | `GET` | `/api/v1/corridor/vms` | Query active advisory states across 4 VMS gantries (-80m, 170m, 420m, 670m) |
| **Corridor & VMS** | `POST` | `/api/v1/corridor/vms/{gantry_id}/override` | Manually override VMS gantry advisory state & text |
| **Corridor & VMS** | `POST` | `/api/v1/corridor/vms/reset` | Reset all VMS gantries to automated corridor coordination |
| **Physical Hardware** | `GET` | `/api/v1/hardware/status` | Query ESP32 connection state, watchdog age, and 24-channel LED states |
| **Physical Hardware** | `POST` | `/api/v1/hardware/test` | Trigger hardware self-test pattern (`CHASE`, `GREEN_WAVE`, `ALL_RED`) |
| **AI Decision Audit** | `GET` | `/api/v1/audit/decisions` | Stream explainable AI decision audit logs with filters |
| **AI Decision Audit** | `GET` | `/api/v1/audit/decisions/{id}` | Retrieve single decision narrative & feature attributions |
| **AI Decision Audit** | `GET` | `/api/v1/audit/summary` | Corridor-wide decision statistics & safety ratio |
| **AI Decision Audit** | `POST` | `/api/v1/audit/explain` | On-the-fly decision explainability & mathematical proof |
| **Replay & Snapshots** | `POST` | `/api/v1/simulations/{id}/replay/load` | Load simulation snapshots into in-memory ReplayController |
| **Replay & Snapshots** | `POST` | `/api/v1/simulations/{id}/replay/play` | Start continuous replay playback |
| **Replay & Snapshots** | `POST` | `/api/v1/simulations/{id}/replay/pause` | Pause replay playback |
| **Replay & Snapshots** | `POST` | `/api/v1/simulations/{id}/replay/seek` | Seek replay buffer to target timestamp |
| **Replay & Snapshots** | `POST` | `/api/v1/simulations/{id}/replay/speed` | Adjust playback speed multiplier (0.5x, 1.0x, 2.0x, 4.0x) |
| **Replay & Snapshots** | `POST` | `/api/v1/simulations/{id}/replay/step` | Step replay forward by `dt` seconds |
| **Replay & Snapshots** | `GET` | `/api/v1/simulations/{id}/replay/status` | Query playback status, timestamp, and buffer size |
| **Replay & Snapshots** | `GET` | `/api/v1/simulations/{id}/snapshots` | Query historical persisted snapshots with time window filter |
| **WebSocket Stream** | `WS` | `/ws/simulations/{id}` | Real-time bidirectional telemetry & control stream for simulation |
| **WebSocket Stream** | `WS` | `/ws/telemetry` | Global real-time telemetry stream across all active simulations |

---

## 3. Environment Variables

| Variable | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `API_HOST` | string | `0.0.0.0` | Binding host address |
| `API_PORT` | integer | `8000` | Port for HTTP & WebSocket server |
| `SAFETY_MODE` | string | `SIMULATION` | Operational mode (`SIMULATION`, `SHADOW_ADVISORY`) |
| `SIMULATION_ONLY` | boolean | `true` | Strict lock preventing live roadside hardware control |
| `DATA_PROVENANCE` | string | `DEMO_FIXTURE`| Provenance tag (`DEMO_FIXTURE`, `SUMO_SIMULATED`) |
| `DEMO_MODE` | boolean | `true` | Toggles fallback demonstration seed data |

---

## Local profiles

Follow [T108](../../docs/v2/local-deployment.md) to start the API on 127.0.0.1 and verify readiness. Use an isolated database for each profile.

## Camera ingestion (T66)

### T88 · Registry health and optional authentication

The [source report](../../docs/v2/camera-source-report.md) explains timestamps and errors. The catalog returns a compact `health` object per source. Catalog and health requests perform no remote reads. An invalid deployment configuration disables the grant list and reports `REMOTE_CONFIG_INVALID` while keeping the local registry available.

For a reviewed API that requires Bearer authentication, set the grant's optional `bearer_token_env` to a dedicated API process variable named `CLEARWAY_CAMERA_TOKEN_<ID>` using uppercase letters, digits or underscores. Supply the value through the deployment secret store. Keep credentials out of URLs, Git and browser variables. A missing or malformed token stops the request. For time-limited permission, set `expires_at` to the approved ISO 8601 deadline with timezone. Expiry blocks cached previews as well as new reads. Existing grants without these fields retain their T66 behavior. Restart the worker after changing or revoking a grant file. Both field candidates remain blocked.

The default camera catalog uses the T65 registry and runs offline. In **Dashboard →
Camera sources & frame preview**, select a source and refresh the observation. A blocked
portal candidate exposes its fallback ID. Opening that replay shows the fixture's ID,
attribution and `REPLAY` label.

| Endpoint | Result |
|---|---|
| `GET /api/v2/cameras` | Source IDs, mode labels, rights, attribution, preview permission and fallback IDs. |
| `GET /api/v2/cameras/{id}/health` | Last known state. Reading health never polls a camera. |
| `GET /api/v2/cameras/{id}/observation` | Sample one approved source or reuse its cached result. Add `?include_preview=true` for an authorized base64 PNG. |

Observations expose `captured_at` and `ingested_at` separately. Capture time requires a
timezone-aware `X-Capture-Timestamp` on the snapshot or on the individual MJPEG part.
Replay reports a relative frame index and a null capture time. Conditional HTTP 304
preserves the last ingestion time. Repeated pixels and old capture times can mark an
observation stale. After an error the timestamps describe the last successful frame,
and `checked_at` identifies the latest attempt. The UI displays one sample per refresh.

### Configuring a reviewed remote source

Remote reads require `V2_CAMERA_INGESTION_ENABLED=true` and a deployment-owned JSON
array at `CAMERA_GRANTS_FILE`. Each entry carries a unique `id`, `name`,
`source_type` (`SNAPSHOT` or `VIDEO`), `url`, `rights_status` (`AUTHORIZED`),
`authorization_ref` for the written grant, `attribution`, `allow_preview`,
`allowed_poll_interval`, `cache_ttl_s` and `stale_after_s`. Times are in seconds.
Enable preview only when the grant covers display to the dashboard audience.
Keep the two T65 portal candidate IDs blocked. Deploy a separate approved source ID
when the operator supplies a documented media endpoint.

`CAMERA_POLICY_JSON` accepts a `hosts` map from exact HTTPS hostnames to reviewed
public unicast IPs and optional `timeout_s`, `max_bytes` and `concurrency`.
The connection goes to the pinned IP on port 443 with TLS verification for the hostname.
The default limit is two active reads, 4 seconds of network timeout and 2,000,000 bytes.
The client rejects redirects and compressed HTTP bodies. Snapshot supports JPEG/PNG.
Video samples one JPEG frame from a multipart MJPEG stream. Replay reads the bundled
digest-verified 64 × 32 Y4M fixture at six FPS.

Source reads are serialized per camera. The next read respects both the grant interval
and cache TTL. A transient timeout or offline source gets at most one inline retry
when its required delay is at most one second. Longer waits defer until a later
request. HTTP 429 honors Retry-After. HTTP 401/403 suspends the source until restart.
These limits are per API process. Use one ingestion worker per grant.

Field previews apply full-frame downsampling and Gaussian blur and strip embedded metadata.
Raw frames exist only while processing a sample. The server keeps at most one sanitized
preview per source in memory, expiring at the configured TTL (at most 60 seconds).
Observation and health responses set `Cache-Control: no-store`.

### Paired shadow comparison (T80)

With `SAFETY_MODE=SIMULATION`, `SIMULATION_ONLY=true` and SUMO tools on the API process's PATH, open **Dashboard → Camera sources & frame preview → Compare baseline and V2 in SUMO**. The browser calls `POST /api/v2/cameras/{source_id}/shadow` with no body. For example, try `clearway-road-replay` or a blocked catalog entry to see the labeled fallback.

The server selects one sample under the existing grant, cache and rate policy. Only a fresh T69 band with a reviewed ROI and model is eligible. The `observed` block includes the source, timestamps, load, ROI and detection confidence. A single image cannot provide flow. Only T69 can supply a tracked video flow measurement. The comparison excludes field imagery and vehicle tracks. The ordinary inspector samples independently under its existing display policy.

For unavailable sources or unusable estimates, `observed.fallback_reason` identifies the failure and `requested_source_id` preserves the original selection. The bundled fallback shows the reviewed synthetic frame, its media clock and manual annotation. Manual confidence and unavailable measurements remain null. The `simulated` block contains the proposed timing, sampled inputs and both [SUMO runs](../../simulation/README.md#paired-shadow-replay-t80). There is no execution route for field devices.

An unknown ID returns 404. Non-simulation modes return 403. One comparison runs per process. Overlapping requests return 429. Missing tools, invalid replay evidence, unsafe timing or incomplete runs return 503. Successful responses use `Cache-Control: no-store`.
