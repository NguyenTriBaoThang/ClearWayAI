# ClearWayAI Web Application (`apps/web`)

Thử VI và EN, dừng phát ở 02:15 và so đèn B. Trình phát Canvas ngoại tuyến và dashboard WebGL có cách đo hiệu năng khác nhau. [Hướng dẫn V2](../../docs/v2/user-guide.md)

Kiểm tra từ gốc dự án trong môi trường phát triển đã cài phụ thuộc.

```bash
python -m pytest -o addopts= -q --import-mode=importlib tests/test_integrated_demo_v2.py
```

## Kiểm thử trình duyệt

Chạy `node apps/web/tests/traffic-routing.mjs --qa` từ gốc kho mã sau khi build. [T106](../../docs/v2/task-reports/T106.md) ghi lại môi trường, kịch bản, ảnh, số đo và các lỗi đang chặn phát hành.

## Ngôn ngữ giao diện / Interface language

Tiếng Việt là mặc định. Nút **VI** và **EN** trên thanh tiêu đề hoặc trang Cài đặt đổi ngôn ngữ ngay trong phiên. Bản demo ngoại tuyến có danh sách chọn ngôn ngữ riêng. Việc chuyển ngôn ngữ giữ nguyên mốc phát, dữ liệu biểu mẫu và mã nhiệm vụ.

Choose **EN** for the English labels used in the guides below. The browser stores the choice in `clearway.language` for the current origin. If storage is blocked, the switch still works for the current page. A standalone demo file can have separate storage.

Use `useTranslation()` from [Language.tsx](src/i18n/Language.tsx) for display labels and add their Vietnamese equivalents to [vi.json](src/i18n/vi.json). Keep protocol values, identifiers and operator input unchanged. The four-file offline player includes its own bilingual text.

After a production build, run `node apps/web/tests/traffic-routing.mjs --language` and `node apps/web/tests/operator-demo.mjs` from the repository root with Chrome, Playwright and the local API dependencies installed.

## V2 scope

Open **Area advisories** at `/advisories` to follow one simulated zone. **Start local demo** loads a private VMS-B example from the API. The receiver processes full snapshots with independent deadlines for the message and optional road suggestion. The mock radio settings affect only this receiver. The integrated sign preview and dashboard gantries use the same renderer and version label. Run `node apps/web/tests/traffic-routing.mjs --citizen` after building, with Chrome and Playwright available. [T99 verification](../../docs/v2/task-reports/T99.md)

Open **Dispatch → SIMULATION → Multi-vehicle arbitration**. Set approaches, priorities and expiry for two or three simultaneous requests. A zero TTL expires that request. Changing any field clears the displayed proposal. Review and approve to compare measured delays at node A. After a production build, run `node apps/web/tests/traffic-routing.mjs --arbitration` from the repository root with Playwright, Chrome and local SUMO available. [T97 evidence](../../docs/v2/task-reports/T97.md)

In **Dispatch → SIMULATION**, start a leg and simulate arrival. The **Scene stop** panel tracks the mock bay, directed access, dwell and both travel times. Choose **Simulate hospital unavailable** to pause transport, select a mock junction and confirm the destination. Refresh a stale stop before pickup. After building, run `node apps/web/tests/traffic-routing.mjs --scene` from the repository root with Playwright and Chrome available. [T96 screenshots](../../docs/v2/task-reports/T96.md)

Open **Experiments → Feeder and diversion replay** to choose one of three matched seeds and a driver response from 0 to 100%. On **Dashboard → 2D Corridor Map & Timeline → HCMC routes**, select the appropriate VMS zone. An active simulated notice colors the feeder amber or red and the permitted bypass green. The map removes expired details locally. [T95 examples](../../docs/v2/task-reports/T95.md)

Open **Experiments → Gate and drain replay** to compare the three policies on a matched SUMO seed. Select a profile and arrival range, then expand **Candidate scores and safety checks** to inspect the proposals and vetoes. The table reads the [T94 artifact](../../simulation/experiments/rolling_gate_drain_results.json) packaged by Vite. Rebuild after regenerating the file. This view sends no commands.

In **Dispatch → SIMULATION**, create the default mission, expand **Review reroute**, select **Heavy traffic** and check twice within 15 seconds. Review both ETA ranges before approval. [T93 browser evidence](../../docs/v2/task-reports/T93.md)

**Dispatch → OBSERVE → Clearance forecast** compares ETA assumptions and 80%, 90% or 95% coverage targets on the T92 SUMO replay. Select **Why this interval?** for the discharge terms. Changing the scenario clears previous values while the next response loads. [Browser evidence](../../docs/v2/task-reports/T92.md)

[T90](../../docs/v2/task-reports/T90.md) adds the reason for a load decision, confidence, distance to the next threshold and ROI overlays. Stale frames hide the previous preview and readings. A detector count of zero can still mean missed vehicles.

**Dispatch → OBSERVE** and **Dashboard → Camera sources & frame preview** share the [T88 health panel](../../docs/v2/camera-source-report.md). Check status reads metadata only. Selecting a permitted source or refreshing an observation can sample a frame under the server's grant limits. The replay has a separate media clock.

For an optional Chrome check, build the web app with the default API URL. With Chrome, Playwright and the API dependencies installed, run `node apps/web/tests/camera-health.mjs` from the root with ports 3000 and 8000 available. The test starts isolated local services with remote camera ingestion disabled.

Select **Dispatch** for OBSERVE, REPLAY or signed SIMULATION. Use [local setup and troubleshooting](../../docs/v2/operations.md) before creating a mission. The [T82 exercise](../../docs/v2/task-reports/T82.md) covers disconnects, two legs and cancellation.

Modern React + Vite + TypeScript web application serving as the primary Traffic Operations Center and 3D Digital Twin command viewport.

## Offline operator demo (T84, T107)

Run `npm run demo` at the repository root and open the printed loopback address. Keep [all six files](public/demo/index.html) together for offline use. From the home page choose the offline comparison. Both 3D views and emulated V2 LEDs share a SUMO tick. Camera observations use an independent clock. See the [integrated presentation guide](../../docs/v2/T107-operator.md).

With Chrome and Playwright available, run `node apps/web/tests/operator-demo.mjs --play-through`. It checks loopback hosting, offline loading, chapter navigation and playback at 10×. Optional environment variables `DEMO_OFFLINE` and `DEMO_SHOTS` select an extracted index.html and a screenshot directory. [Presenter guide](../../docs/v2/T84-operator.md) · [Evidence](../../docs/v2/task-reports/T84.md)

## Điện Biên Phủ replay (T81)

Open `/digital-twin` and select **HCMC · SUMO**. The legacy single and split views remain available. Drag the map to orbit, scroll to zoom or choose **Overview**, **Chase EV** or a junction. The junction view marks its feeder entry and downstream exit. Selecting the scene or hospital focuses the simulated stop. Play, pause, scrub or change the speed of the SUMO clock. Chase seeks to the first reported ambulance position if it is currently absent.

Select **ROI 01** to focus the simulated input approach and display the reviewed seed frame. **Play clip** loops the project-owned two-second camera replay independently at six frames per second. The cyan polygon is the reviewed upper lane, yellow marks the virtual stop line and violet indicates masks. Only frames 6, 8 and 10 carry manual count and load labels. Camera flow remains unknown. The clip comes from a synthetic eastbound lane. Only its congestion band transfers to the HCMC scenario.

The [Three.js view](src/features/digital-twin/HcmcTwin.tsx) loads [pinned SUMO and clip data](public/twin/hcmc.json) and [OSM footprints](public/twin/footprints.json) on demand. The browser needs WebGL and no live feeds. The T80 pair contains no T77 readiness confirmation, so junction indicators remain gray. Green requires fresh simulated evidence. Vehicle positions derive from SUMO's front-bumper coordinates, with interpolation between consecutive observations of the same vehicle. The performance counter measures rendering locally.

Map data © OpenStreetMap contributors, [ODbL 1.0](https://www.openstreetmap.org/copyright). [Rebuild instructions](../../simulation/README.md#browser-replay-export-t81) · [Results](../../docs/v2/task-reports/T81.md)

Open **Camera wall** at `/cameras` or use **Cameras along this route** in a simulated dispatch. The latter opens a snapshot of the directed edge IDs in another tab. The 1, 4 and 9 tile layouts sample visible, display-authorized sources only. Low bandwidth reduces concurrency to one and waits at least five seconds between reads per source. Plain preview keeps server privacy masking. Edit vertices with numeric inputs, validate the overlay and export the annotations for review. Drafts last until leaving the page. Run `node apps/web/tests/traffic-routing.mjs --wall` after building with Chrome and Playwright installed. [T102 checks](../../docs/v2/task-reports/T102.md)

Enable **Observation** to display an independent camera panel. **Reviewed ROI** shows the manual count only on labeled frames. **Test grid · Synthetic clip** projects detected contacts onto a separate analytical grid with purple diamonds, one second of history and an error ring. **Authorized cameras** reads the API catalog and starts sampling only after you choose a listed video or snapshot. The overlay never requests images from a field source. Disable **Simulation** to pause and hide SUMO. Run `node apps/web/tests/hcmc-browser.cjs --observation` after building with Chrome and Playwright available. [T101 evidence](../../docs/v2/task-reports/T101.md)

The [T100 replay](../../docs/v2/task-reports/T100.md) loads the scene module and [vehicle prototypes](public/twin/fleet.glb) when opened. Detailed models appear within 160 m of the camera. The junction panel reports longitude and latitude in WGS84 and the simulated light for each approach. A green traffic light alone never confirms corridor readiness. See the [asset manifest](public/twin/manifest.json) for licenses and hashes. Run `node apps/web/tests/hcmc-browser.cjs --registration` with Playwright and Chrome after a production build to recapture the Vietnamese views and measure frame intervals.

---

## 1. Directory Structure

```
apps/web/
├── public/                 # Static public assets
├── src/
│   ├── components/         # Reusable UI primitives (PanelFrame, StatusPill, KpiTile, LoadingSkeleton)
│   ├── features/
│   │   ├── corridor/       # 2D Corridor Route Map, Moving-Horizon Timeline & VMSAdvisoryCard.tsx
│   │   ├── dashboard/      # Operations Center real-time context (OperationsContext.tsx)
│   │   ├── digital-twin/   # Three.js WebGL canvas (DigitalTwinCanvas, VMSOverheadGantryMesh, SceneController, MultiIntersectionRoadNetwork, DualSimulationComparison, SumoTrajectorySource, CorridorSyncBridge)
│   │   └── operations/     # Blueprint cards (V2X, PhaseTiming, AdaptiveSignal, IoT, Analytics, Controls, DecisionAuditDrawer)
│   ├── layout/             # Shell, TopBar (clocks, modes, WebSocket status), Sidebar navigation
│   ├── pages/              # Route pages (DashboardPage, DigitalTwinPage, SimulationPage, ExperimentsPage)
│   ├── services/           # Typed API client (api.ts) & WebSocket stream client (websocket.ts)
│   ├── types/              # Frontend TypeScript interfaces (domain, dashboard, api contracts)
│   ├── App.tsx             # React Router routing
│   ├── index.css           # Responsive Cyber Grid dark theme styling (4K to mobile)
│   └── main.tsx            # Application entrypoint
├── Dockerfile              # Multi-stage Nginx container build
├── package.json            # Web dependencies (Three.js, Lucide, React Router)
├── tsconfig.json           # Strict TypeScript configuration
├── vite.config.ts          # Vite bundler configuration
└── README.md
```

---

## 2. Environment Variables

| Variable | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `VITE_API_BASE_URL` | string | `http://localhost:8000` | Backend API root URL |
| `VITE_WS_BASE_URL` | string | `ws://localhost:8000` | Backend WebSocket stream URL |
| `VITE_DEMO_MODE` | boolean | `true` | Enables offline demonstration fixtures |

---

## 3. Local checks

```bash
npm --prefix apps/web test
npm --prefix apps/web run build
```

[Local server profiles](../../docs/v2/local-deployment.md) · [Measured rendering limits](../../docs/v2/task-reports/T106.md)

## 4. 3D Digital Twin features

- **True WebGL Canvas:** Renders a genuine Three.js WebGL canvas with perspective isometric camera, ground grid, directional lighting, and active FPS counter.
- **1,000m Arterial Corridor World:** Full procedural 3D model spanning 5th Avenue across 4 sequential intersections (Node A: Maple St 0m, Node B: Oak St / INT-0457 250m, Node C: Pine St 500m, Node D: Elm St 750m) and the Metropolitan Trauma Center Hospital (850m).
- **SUMO-to-3D Real-Time Telemetry Sync:** Ingests live microscopic simulation snapshots via WebSocket/REST with coordinate mapping (SUMO x/y -> 3D X/Z), linear interpolation, and dead-reckoning extrapolation.
- **Dynamic Preemption Green Waves:** Coordinates 16 physical signal poles and green wave hold upon approach of priority emergency vehicle (AMB-339) with 3.5s failover watchdog to fixture.
- **Split-View 3D Simulation Comparison:** Synchronized side-by-side dual viewport comparing Baseline B0 (Fixed-Time Webster, 2 stops, 108s) against ClearWay AI (Moving-Horizon Pre-clearance, 0 stops, 60s, -44.4% delay) with linked cameras and live KPI delta overlay.
- **Explainable AI Decision Audit & Telemetry:** Real-time transparent inference logs (`DecisionAuditDrawer.tsx`) breaking down mathematical JIT pre-clearance formulation ($\Delta t = \text{ETA} - \hat{T}_{\text{clear}} - T_{\text{trans}} - T_{\text{buf}}$), feature attribution weights, natural language decision narratives, and NEMA TS2 MMU safety verification status.
- **Physical Signal Infrastructure:** 16 physical 3D mast signal poles across all 4 intersections with independent phase control and preemption hold.
- **Variable Message Signs (VMS) 3D Gantries:** 4 overhead truss gantries positioned ahead of Nodes A–D (-80m, 170m, 420m, 670m) with dynamic LED canvas textures displaying 4 advisory modes (`CLEAR_CORRIDOR`, `PREPARE_TO_YIELD`, `CAUTION_EMERGENCY`, `NORMAL_SPEED`).
- **Real-Time VMS Advisory Card:** Tactical dashboard widget (`VMSAdvisoryCard.tsx`) providing active gantry status, target lane indications, and live countdown timers.
- **Corridor Camera Presets:** Smooth lerp transitions between full corridor overview (`corridor`), individual intersection close-ups (`nodeA`, `nodeB`, `nodeC`, `nodeD`), trauma center (`hospital`), and vehicle chase (`chase`).
- **No Fake Overlays:** Strictly does not use static screenshots or stock images as pseudo-3D scene representations.
- **Unimplemented Routes:** Routes without connected backend modules display a clear `STATUS: NOT_IMPLEMENTED` card indicating the scheduled roadmap task.
