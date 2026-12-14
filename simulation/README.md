# ClearWayAI Microscopic Traffic Simulation (`simulation`)

## V2 scope

Rebuild the [integrated demo](../docs/v2/task-reports/T107.md) from the repository root with `python -m simulation.experiments.export_integrated_demo`. The exporter verifies the pinned SUMO pair and uses the registered local YOLO11s weights on the project-owned clip. Offline viewers need only the six portable demo files.

Run `python -m simulation.experiments.final_benchmark --report-only` to rebuild [T105 tables and error plots](../docs/v2/task-reports/T105.md) from the archived attempts. Run `python -m simulation.experiments.final_benchmark --output .clearway/t105` for a new experiment with SUMO and netconvert 1.29.0 on PATH. Each block checks all seven policies and shares a realization only within the same demand and signal schedule.

T104 enumerates reviewed decision branches with `python -m simulation.experiments.ppo_rollouts --output .clearway/branches.json`. Use SUMO 1.29.0 and netconvert. The [frozen runs](experiments/ppo_rollouts.json) preserve the safety decisions, including real solver timeouts. [Training, held-out network and limitations](../docs/v2/task-reports/T104.md)

Run `python -m simulation.experiments.evaluate_diversion` with SUMO 1.29.0 and netconvert on PATH. The runner extends a temporary copy of the four-node network and assigns 0–4 of four eligible trips to a parallel route before departure. The same departures, requested destinations and seeds are used for every share. The T94 fixed policy still requires a reviewed gate. [Measurements](experiments/diversion_results.json) include all completed trips and feeder and parallel queues. [T95 limitations](../docs/v2/task-reports/T95.md)

Run `python -m simulation.experiments.evaluate_rolling_gate_drain` with SUMO 1.29.0 and netconvert on PATH to reproduce the [T94 policy comparison](experiments/rolling_gate_drain_results.json). Use `--output` for a separate result file. Each profile and seed uses the same realized demand across three policies and two forecast ranges. Every decision reconstructs the committed prefix, validates both signal programs and checks vehicle and signal history. The run aborts on incomplete realized trips. [Method and limitations](../docs/v2/task-reports/T94.md)

With SUMO 1.29.0 and netconvert on PATH, `python -m ai.clearance.calibrate_plan --generate` regenerates [T92 paired scenarios](experiments/uncertainty_episodes.json), calibrates and scores the frozen T91 discharge model. The single simulated movement is link 408246393#5. Keep seeds 92001–92030 for calibration and 92031–92050 for evaluation.

Run `python -m simulation.experiments.plan_clearance` with SUMO and netconvert on PATH to regenerate [224 paired episodes](experiments/plan_clearance_episodes.json) on the T79 network. Each seed shares demand and pre-decision history across four gateway-reviewed schedules. [T91 timing and censoring rules](../models/clearance/plan_v2/MODEL_CARD.md)

[T86](../docs/v2/research-plan.md) proposes a paired SUMO evaluation against B5 across the signal cycle. Its [design file](../docs/v2/T86-design.json) describes future experiments. The current T83 runner supports B0–B5 at fixed dispatch timing.

For first use, open the [offline operator package](../docs/v2/T84-operator.md). For paired experiments use the [T83 methodology](../docs/v2/task-reports/T83.md) and the commands below. All signal plans remain inside the [simulation boundary](../docs/v2/safety.md).

Orchestrates microscopic traffic modeling using **Eclipse SUMO** and the Python **TraCI** interface.

---

## 1. Directory Structure

```
simulation/
├── sumo/                   # Network definitions (.net.xml, .nod.xml, .edg.xml, .con.xml, .tll.xml)
├── scenarios/              # Traffic demand scenarios (Free, Normal, Peak, Spillback)
├── traci/                  # TraCI simulation manager, step controllers, and replay serializers
├── baselines/              # Standardized baseline signal controllers (B0, B1, B2, B3) (Task 44)
├── experiments/            # Scientific benchmark evaluator & demo scenario runner (Tasks 45, 55)
└── README.md
```

---

## 2. Microscopic Traffic Modeling Features

- **Synthetic Arterial Corridor:** 4 sequential intersections (Nodes A–D) connecting feeder routes to a central medical center approach.
- **Motorcycle Sublane Model:** Realistic lateral clearance and filtering between queuing vehicles (`latAlignment="arbitrary"`).
- **Blue-Light Vehicle Dynamics:** Emergency ambulances with custom right-of-way yielding logic.
- **Deterministic Replay:** Each scenario is locked by seed, allowing identical replication of baseline (Fixed-Time) and ClearWay AI experimental runs.

---

## 3. Running Simulations

```bash
# Run simulation step via CLI (requires SUMO installed)
python -m simulation.traci.manager --scenario peak --seed 42
```

---

### Điện Biên Phủ, Ho Chi Minh City (T79)

Run from the repository root with SUMO and netconvert 1.29.0 on PATH. The command uses the pinned map extract offline. The first two PowerShell lines select the local Windows SUMO package when installed in the project virtual environment.

```powershell
$env:SUMO_HOME = (Resolve-Path .venv/Lib/site-packages/sumo).Path
$env:PATH = "$env:SUMO_HOME/bin;$env:PATH"
python -m simulation.experiments.hcmc_corridor
sumo-gui -c simulation/output/hcmc_dien_bien_phu/balanced_79/replay.sumocfg
```

The builder writes a projected network, six runnable cases and a JSON report under `simulation/output/hcmc_dien_bien_phu`. Use `--output` to select a different directory. Each case includes the demand file, configuration, completed trips, pickup stop, actual routes, collision log and vehicle position trace. Compare `trace_sha256` for matching cases. The digest covers the simulated timesteps and excludes the run-specific SUMO header. Use the same case files and ambulance policy for all controllers in a comparison.

The one-way route follows 1,049.5 m of Điện Biên Phủ and passes four modeled signals. The vehicle named `ev` parks for 20 seconds at a fictional scene and ends its trip at a simulated hospital. All demand and signal timings are simulation assumptions. The model gives each vehicle approach a separate protected stage and reserves a stage for pedestrians. Sidewalks and crossings are inferred. The case includes no pedestrian demand. [Scenario manifest](scenarios/hcmc_dien_bien_phu/manifest.json) · [Verification and limitations](../docs/v2/task-reports/T79.md)

Map geometry © OpenStreetMap contributors. The clipped road database and derived network are available under ODbL 1.0. The source retains OSM identifiers, versions, coordinates and timestamps. [Clipped extract](scenarios/hcmc_dien_bien_phu/corridor.osm.xml) · [OpenStreetMap attribution](https://www.openstreetmap.org/copyright) · [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/)

## 4. Standardized Baselines (`simulation/baselines`)

Provides standardized signal controllers for fair, reproducible scientific benchmarking:
- **B0: Fixed-Time Webster (`b0_fixed_time.py`):** Fixed 72s cycle, zero priority preemption. Negative control.
- **B1: Reactive Local (`b1_reactive.py`):** Traditional localized optical preemption triggered 100m upstream of stopline.
- **B2: Static Corridor Lockout (`b2_corridor.py`):** Static green-wave locking all arterial phases simultaneously upon EV corridor entry.
- **B3: ClearWay AI (`b3_clearway.py`):** Moving-horizon predictive pre-clearance with JIT shockwave evacuation.

---

## 5. Scientific Benchmark Evaluator (`simulation/experiments`)

Managed via `simulation/experiments/scientific_evaluator.py`:
- Automates multi-seed, multi-scenario Monte Carlo runs comparing B0, B1, B2, and ClearWay AI.
- Evaluates 6 core metrics:
  1. Emergency Vehicle Corridor Travel Time ($s$)
  2. Number of Complete Emergency Vehicle Stops ($stops$)
  3. Average Emergency Vehicle Travel Speed ($km/h$)
  4. Average Cross-Street Private Vehicle Delay ($s$)
  5. Cross-Street Maximum Queue Spillback ($m$)
  6. Signal Safety Invariants (INV-01 to INV-06) Compliance Rate ($pct$)
- Emits publication-grade JSON reports and tabular summaries.

```bash
# Execute scientific benchmark evaluation across all 4 controllers
python simulation/experiments/scientific_evaluator.py --scenario peak --seeds 42,43,44
```

---

## 6. Live Demo Scenario Orchestrator (`demo_scenario_runner.py`)

Managed via `simulation/experiments/demo_scenario_runner.py`:
- Orchestrates multi-act demonstration runs (`docs/DEMO_SCENARIOS.md`):
  - **Act 1:** Congested Arterial Baseline ($t = 0\text{--}30\text{s}$)
  - **Act 2:** Emergency Vehicle Dispatch & Predictive JIT Clearing ($t = 30\text{--}80\text{s}$)
  - **Act 3:** Post-Clearance Smooth Recovery & Civil De-escalation ($t = 80\text{--}120\text{s}$)
- Ingests real-time VMS advisory states, MMU safety gating, and ESP32 telemetry, saving a timeline JSON replay (`demo_timeline.json`).

```bash
# Execute automated demo run
python simulation/experiments/demo_scenario_runner.py --output demo_timeline.json
```

## Paired shadow replay (T80)

From the repository root, expose the local Eclipse SUMO binaries to Python. Start the API in this same environment for the [dashboard comparison](../apps/api/README.md#paired-shadow-comparison-t80).

```powershell
$env:SUMO_HOME = (Resolve-Path .venv/Lib/site-packages/sumo).Path
$env:PATH = "$env:SUMO_HOME/bin;$env:PATH"
python -c "from simulation.experiments.shadow_corridor import run_pair; print(run_pair('FREE'))"
```

Only the aggregate load band transfers to the T79 Điện Biên Phủ map. These are scenario assumptions for a sensitivity experiment. The source ROI can be on a different road. Its pixel coordinates, vehicle identities and measured stop-line flow never become SUMO positions or exact arrivals.

| Band | Initial cars on approach | Arterial arrivals in 180 s | Proposed protected green |
| --- | ---: | ---: | ---: |
| FREE | 3 | 30–59 | 38 s |
| MODERATE | 9 | 60–89 | 40 s |
| HEAVY | 18 | 90–119 | 42 s |
| CRITICAL | 27 | 120–149 | 44 s |

The [experiment](experiments/shadow_corridor.py) places rows of three stationary cars 10 m apart upstream of the first light. It checks insertion at simulation time zero. Seed 80 selects an integer arrival count uniformly within the band and samples distinct departure seconds. The arterial uses T79's balanced mix. The four shared side approaches receive 60 cars in total. Both runs share one demand file by content, one seed and identical ambulance behavior.

The baseline uses 36 s of protected arterial green. Shadow V2 extends that stage on all four signals. Both cycles must pass the Safety Gateway. The T74 feeder gate remains withheld because its approved program covers the synthetic node A. All files are temporary. The response includes demand, network and trajectory digests, emergency braking warnings and mission timestamps. [Verification and limitations](../docs/v2/task-reports/T80.md)

## Browser replay export (T81)

Use the same SUMO environment as T80 and run `python -m simulation.experiments.export_hcmc_twin` from the repository root. This rebuilds both runs, compares V2 with the pinned T80 evidence, then exports the verified network and all occupied FCD ticks to the [web application](../apps/web/README.md). The API keeps its temporary-file behavior. Only the local Python runner accepts an optional V2 export directory.

The browser uses WGS84 longitude and latitude, projected to UTM 48N (EPSG 32648) with the SUMO network offset added in metres. The scene origin is the midpoint of the first and last route coordinates. Three.js X increases east, Y points up and Z increases south. For SUMO bearing θ clockwise from north, the model's +Z nose turns by 180° − θ around Y. Each initial or final lane position is normalized by lane length before measuring along the polyline. The marked feeder entry and exit are illustrative points 75% along the incoming lane and 25% along its outgoing continuation.

T100 groups controlled vehicle movements by incoming edge only after checking their destination junction and identical signal phases. The export expects the T80 static program with zero offset. Run `node --experimental-strip-types apps/web/scripts/export-fleet.mjs` from the root after refreshing the replay to rebuild the MIT vehicle models and [asset checksums](../apps/web/public/twin/manifest.json). This requires Node 22.6+ and installed web dependencies.

The default rebuild reuses the committed [footprints](../apps/web/public/twin/footprints.json). To regenerate them, supply the original T79 OSM response via `--osm PATH` with pyproj and Shapely installed. The derivative records the source URL, retrieval time, raw checksum and projection. It includes valid closed building ways outside relations, at least 8 m² and more than 8 m to at most 155 m from the route. Buildings use a uniform illustrative 8 m extrusion. Map data © OpenStreetMap contributors, [ODbL 1.0](https://www.openstreetmap.org/copyright).

## Operator replay export (T84)

The [offline recording](../apps/web/public/demo/recording.js) ships with the browser demo. To rebuild, use the T83 environment with SUMO 1.29.0 and run `python -m simulation.experiments.export_operator_demo` from the repository root. The [exporter](experiments/export_operator_demo.py) reruns the reference trace and the medium seed 84 B2/B4 pair. It compares decisions, realized events and metrics with T83 before exporting. T76 provides a local advisory and T81 supplies the project-owned clip. [Operator guide](../docs/v2/T84-operator.md)

## Paired benchmark (T83)

Run from the repository root with the Python dependencies in `requirements.txt` and both `sumo` and `netconvert` on PATH. The archived run uses SUMO 1.29.0. This command creates a fresh local directory and runs all nine scenarios and five seeds with six policies each.

```powershell
$env:SUMO_HOME = (Resolve-Path .venv/Lib/site-packages/sumo).Path
$env:PATH = "$env:SUMO_HOME/bin;$env:PATH"
$out = Join-Path $env:TEMP ("clearway-t83-" + [guid]::NewGuid())
python -m simulation.experiments.benchmark_v2 --output $out
```

For a smaller run, add `--cases medium route_change --seeds 83 84`. The runner writes one JSON line per attempt. If any vehicle is unfinished after 420 s, a second pass allows 840 s for all six policies in that block. Both logs remain on disk. Use `--extend-incomplete` to finish eligible blocks after an initial pass. Use `--report-only` to regenerate tables and plots from saved logs without invoking SUMO. Both options take the same `--output` directory. Missing, failed or unmatched trials and observed collisions produce a nonzero exit. Unavailable readiness values remain blank.

The [T83 report](../docs/v2/task-reports/T83.md) explains the policy mapping, observed data, paired intervals and limitations. The B2 label in this experiment refers to the previous ClearWay controller, implemented by `B3ClearWayController` in the original baseline package.

