# ClearWayAI Coordination & Safety Controller (`controller`)

Kiểm tra điều kiện thoát, hạn hiệu lực và phục hồi. Mọi đề xuất điều khiển trong SUMO đều phải qua Signal Safety Gateway. [Hướng dẫn V2](../docs/v2/safety.md)

Kiểm tra từ gốc dự án trong môi trường phát triển đã cài phụ thuộc.

```bash
python -m pytest -o addopts= -q --import-mode=importlib tests/test_signal_safety_gateway.py
```

## V2 scope

[Dispatch recovery](../docs/v2/task-reports/T98.md) keeps the mission, active route identity, original deadline, released segments and accepted sequence on disk. The in-memory planner rebuilds its view after a restart. A fresh position and new evidence are required for priority. The [watchdog replay](../simulation/experiments/evaluate_watchdog.py) checks the already reviewed signal program and side queues in isolated SUMO.

### Multi-vehicle arbitration (T97)

[The scheduler](scheduler/mission_arbitration.py) enumerates complete orders at SUMO node A and books the incoming segment, crossing and exit together. It excludes cancelled and expired requests. Each admitted vehicle must start within the wait cap and finish its window by expiry. Within each operator tier, it minimizes the longest wait first. The local gateway reviews the protected durations, then the simulator checks the generated program against the network conflict matrix. Only the signed approval starts a run.

Independent T72 missions use a separate readiness check under the planner lock. The first valid observation set reserves both endpoints of each ready link until the earliest evidence expiry. A competing request gets `MISSION_CONFLICT` and no handover. Refresh reconciles the entire set on passage, cancellation, expiry and route change. This conservative exclusion also covers opposing directions.

### Two-leg simulation (T96)

[Scene access](mission/scene_zone.py) filters incoming and outgoing links by direction, closure, dimensions, storage and access evidence. The scheduler keeps the original scene visible when the T64 destination buffer moves to the hospital. It vetoes a gate on a protected movement and suppresses diversion suggestions onto scene links. Existing pedestrian, rescue and minimum service checks remain in force. Stopping releases leases and mock notices. A stationary GPS fix within 50 m and less than 15 seconds old is required for arrival and pickup. The mission audit supplies exercise times. Missing endpoints yield null durations.

### Feeder monitoring and diversion (T95)

[Feeder review](vms/feeder.py) indexes directed forks that can reach the next priority link. The gate check budgets for zero diversion, including the six-second hold, observation age and service time. The parallel path must accommodate all eligible arrivals with at least one place left on every link. Missing evidence, a prohibited turn or an exit that could block priority access suppresses the suggestion. [The publisher](vms/network_advisory.py) also checks shared links across simultaneous notices. [Inputs and expiry](../docs/v2/api.md)

### Rolling gate and drain review (T94)

[The rolling controller](scheduler/rolling_gate_drain.py) evaluates two crossing-platoon arrival forecasts for each combination of a 0 or 6 s feeder hold and 0, 6 or 12 s of additional downstream service. A hold needs a current T74 grant. At a boundary, at most 6 s of extra discharge can take effect. A longer proposal needs a safe shorter program and a new decision at the next boundary.

Each score combines 8 × EV delay, civilian vehicle-seconds of delay, 4 × side P95 wait, 20 × side spillback lane-seconds, 2 × state changes and 2 × recovery seconds. The smallest worst-case score wins. Incomplete inputs, conflicts, insufficient receiving space, missing pedestrian clearance, excessive red and branch saturation prevent approval. A timeout discards the partial ranking. Only the reviewed continuation can remain in effect. [Scope, checks and matched runs](../docs/v2/task-reports/T94.md)

[Traffic routing](routing/traffic_route.py) separates travel time from storage cost, rejects blocked directed links and includes turn and final access delays. The signed console holds the planner lock across exact proposal revalidation, replacement and lease refresh. [T93 scenario and limits](../docs/v2/task-reports/T93.md)

The [deadline calculation](scheduler/uncertainty.py) subtracts the upper clearance bound, transition and buffer from the earliest ETA. The T91 target starts at the decision and already includes the phase delay, so the T92 replay uses zero additional transition. Missing bounds suppress the deadline. The [T92 advisory](../docs/v2/task-reports/T92.md) cannot reserve a signal.

The [mission reference](../docs/v2/api.md) distinguishes PARTIAL travel in a demo from a verified approach. See [the gateway and deployment limits](../docs/v2/safety.md) for receiving space, the A turn grant, the B service increment and recovery.

Contains the core moving-horizon multi-intersection corridor coordinator and the mathematically verified **Signal Safety Gateway**.

---

## 1. Directory Structure

```
controller/
├── mission/                # Emergency Mission lifecycle manager & Multi-Node ETA estimator (Task 37)
├── scheduler/              # Moving-horizon multi-node pre-clearance scheduler & corridor coordinator (Tasks 38 & 39)
├── recovery/               # Post-transit smooth recovery state machine (Task 40)
├── safety/                 # Deterministic Signal Safety Gateway & Conflict Matrices (Task 41)
├── vms/                    # Variable Message Signs (VMS) advisory engine ahead of 4 nodes (Task 53)
├── hardware/               # ESP32 serial bridge, virtual emulator & interactive testbench CLI (Task 54)
├── audit/                  # Explainable AI decision audit logger & narrative generator (Task 42)
├── security/               # STRIDE threat model, V2X HMAC signature validation & anti-replay
└── README.md
```

---

## 2. Emergency Mission Lifecycle & Multi-Node ETA (Task 37 VERIFIED)

Managed via `controller/mission/`:
- **State Machine Lifecycle:** `PENDING` $\to$ `DISPATCHED` $\to$ `APPROACHING` $\to$ `CORRIDOR_TRANSIT` $\to$ `ARRIVED` (with `ABORTED` / `COMPLETED` handling).
- **Multi-Node Kinematic ETA:** Calculates exact arrival times to each intersection stopline along the 1300m corridor:
  - Node A: Stopline $x = 0.0\text{ m}$ (Distance from West Entry: $200\text{ m}$)
  - Node B: Stopline $x = 300.0\text{ m}$ (Distance: $500\text{ m}$)
  - Node C: Stopline $x = 600.0\text{ m}$ (Distance: $800\text{ m}$)
  - Node D: Stopline $x = 900.0\text{ m}$ (Distance: $1100\text{ m}$)
  - Metropolitan Hospital: Egress Stopline $x = 1100.0\text{ m}$ (Distance: $1300\text{ m}$)
- **Kinematic Formula:** Non-linear acceleration curve ($a = 3.5\text{ m/s}^2$) up to priority cruise speed ($v = 18.5\text{ m/s} \approx 66.6\text{ km/h}$) with dynamic traffic drag and weather adjustments.
- **Latency SLA:** Sub-millisecond calculation ($< 0.5\text{ ms}$).

---

## 3. Just-In-Time Pre-Clearance Algorithm (Task 38 VERIFIED)

Managed via `controller/scheduler/preclearance_controller.py`:
- **Pre-Clearance Trigger Formulation:**
  $$\Delta t_{\text{trigger}} = \text{ETA}_{\text{EV}} - \hat{T}_{\text{clear}} - T_{\text{transition}} - T_{\text{buffer}}$$
  - $\text{ETA}_{\text{EV}}$: Kinematic arrival time evaluated by `MultiNodeETAEvaluator`.
  - $\hat{T}_{\text{clear}}$: Queue discharge shockwave duration predicted by `UnifiedClearancePredictor` (Champion models: Gradient Boosting / GRU).
  - $T_{\text{transition}}$: Deterministic safety clearance interval ($T_{\text{yellow}} + T_{\text{all\_red}}$) respecting cross-street minimum green ($10.0\text{s}$).
  - $T_{\text{buffer}}$: Configurable safety margin ($2.0\text{s}$) absorbing arrival noise.

- **Deterministic Pre-Clearance State Machine:**
  ```mermaid
  stateDiagram-v2
      [*] --> MONITORING: Mission Inactive
      MONITORING --> ARMED: Mission Dispatched
      ARMED --> TRANSITIONING: Delta_trigger <= 0
      TRANSITIONING --> HOLDING_GREEN: Yellow & All-Red Complete
      HOLDING_GREEN --> EV_PASSING: Dist <= 50m
      EV_PASSING --> CLEARED: Dist > Stopline + 15m
      CLEARED --> RECOVERING: Hand-off to Recovery
      RECOVERING --> MONITORING: Nominal Plan Restored
      HOLDING_GREEN --> MONITORING: Watchdog Timeout (>60s)
  ```

- **Fail-Safe & Anti-Starvation Guards:**
  - Maximum green hold watchdog ($60.0\text{s}$) aborts preemption if the emergency vehicle breaks down or stalls.
  - Automatic fallback to Tier 1 Kinematic Shockwave or Tier 2 Safe Default ($25.0\text{s}$) if AI perception or state confidence degrades.

---

## 4. Moving-Horizon Corridor Coordinator (Task 39 VERIFIED)

Managed via `controller/scheduler/corridor_coordinator.py`:
- **Moving-Horizon Coordination Window:**
  - Spatial lookahead horizon ($H_{\text{dist}} = 750.0\text{m}$) and temporal horizon ($H_{\text{time}} = 45.0\text{s}$).
  - Nodes outside the moving horizon remain in nominal Webster fixed-time or adaptive signal cycles, avoiding premature network-wide cross-street gridlock.
- **Cascading Green Wave Offset Synchronization:**
  - Dynamic inter-node offset:
    $$\Delta t_{\text{offset}}(k, k+1) = \text{ETA}(k+1) - \text{ETA}(k) \approx \frac{300\text{ m}}{18.5\text{ m/s}} \approx 16.2\text{ s}$$
  - Green wave band cascades smoothly along Nodes A $\to$ B $\to$ C $\to$ D, opening green just-in-time as the vehicle progresses.
- **Queue Spillback Detection & Pre-emptive Flushing:**
  - Monitors link storage occupancy ($L_{\text{queue}} > 0.5 \times \text{LinkLength}$, e.g. $> 150\text{m}$ on a 300m link).
  - Pre-emptively advances downstream node trigger time by $\Delta t_{\text{advance}} = \min(12.0\text{s}, \frac{L_{\text{queue}} - 150}{v_{\text{discharge}}})$ to flush downstream queues before the upstream platoon arrives.
- **Immediate Tail Recovery Handoff:**
  - As soon as the emergency vehicle clears an intersection stopline by $15\text{m}$, that node is immediately freed from green hold and marked as `CLEARED`, handing off to the recovery controller.
- **Corridor Lifecycle State Machine:**
  `STANDBY` $\to$ `CORRIDOR_ARMED` $\to$ `ACTIVE_GREEN_WAVE` $\to$ `TRANSIT_IN_PROGRESS` $\to$ `ALL_CLEARED`.

---

## 5. Post-Clearance Smooth Recovery State Machine (Task 40 VERIFIED)

Managed via `controller/recovery/recovery_controller.py`:
- **Green Debt Formulation:**
  $$G_{\text{debt}} = \min\left(36.0\text{s}, T_{\text{preempt}} \times \frac{G_{\text{cross}}}{C} + \frac{L_{\text{queue}}}{v_{\text{sat}}}\right)$$
  - Quantifies unserved cross-street vehicle demand accumulated during priority preemption hold.
- **Multi-Cycle Amortization (Anti-Shock Recovery):**
  - Spreads green debt repayment over $N_{\text{cycles}} = 3$ cycles:
    $$\Delta g_{\text{bonus}}^{(c)} = \min\left(12.0\text{s}, \frac{G_{\text{debt\_remaining}}}{N_{\text{cycles}} - c + 1}\right)$$
  - Enforces safety split bounds: Arterial green floor $G_{\text{art\_min}} \ge 15.0\text{s}$, Cross green cap $G_{\text{cross\_max}} \le 45.0\text{s}$.
- **Master Clock Offset Resynchronization:**
  - Re-aligns local cycle offset with corridor master clock ($\delta\phi \le 1.5\text{s}$) to smoothly restore multi-intersection green waves.
- **Deterministic State Machine:**
  `INACTIVE` $\to$ `HANDOFF` $\to$ `COMPENSATING` $\to$ `RESYNCHRONIZING` $\to$ `EQUILIBRIUM_RESTORED`.
- **Fail-Safe Watchdog:** Maximum recovery ceiling $180.0\text{s}$ forces equilibrium if unexpected disruptions occur.

---

## 6. Independent Signal Safety Gateway (Task 41 VERIFIED)

Managed via `controller/safety/signal_safety_gateway.py`:
Emulates a zero-trust hardware **Malfunction Management Unit (MMU)** / **Conflict Monitor Unit (CMU)** intercepting all proposed phase commands before execution:
1. **INV-01 (Conflict-Free Vehicular Mutual Exclusion):**
   - Intercepts and blocks conflicting green-green and green-yellow commands; trips immediately to `FAILSAFE_ALL_RED`.
2. **INV-02 (Minimum Green Interval Enforcement):**
   - Enforces $T_{\text{min\_green}} \ge 10.0\text{s}$. Clamps early truncation attempts safely to Green.
3. **INV-03 (Maximum Green Ceiling Enforcement):**
   - Enforces $T_{\text{max\_green}} \le 75.0\text{s}$. Forces transition to Yellow to prevent cross-street starvation.
4. **INV-04 (Mandatory Yellow Change Interval):**
   - Enforces ITE kinematic stopping interval ($T_{\text{yellow}} \ge 3.0\text{s}$). Prohibits skipping or truncating Yellow.
5. **INV-05 (Mandatory All-Red Clearance Interval):**
   - Enforces intersection box clearance interval ($T_{\text{all\_red}} \ge 2.0\text{s}$) before granting conflicting green.
6. **INV-06 (Heartbeat Watchdog & Communication Loss Fallback):**
   - If telemetry or heartbeat signal is lost for $> 2.0\text{s}$, autonomously reverts to `FALLBACK_WEBSTER` localized fixed-time coordination.
- **Latency SLA:** Hardware-level sub-millisecond evaluation ($< 0.1\text{ ms}$).

---

## 7. Variable Message Signs (VMS) Advisory System (Task 53 VERIFIED)

Managed via `controller/vms/vms_manager.py`:
- The simulated corridor places four gantries upstream of their junctions:
  - Gantry 1: $x = -80.0\text{ m}$ (Ahead of Node A at $x = 0\text{ m}$)
  - Gantry 2: $x = 170.0\text{ m}$ (Ahead of Node B at $x = 250\text{ m}$)
  - Gantry 3: $x = 420.0\text{ m}$ (Ahead of Node C at $x = 500\text{ m}$)
  - Gantry 4: $x = 670.0\text{ m}$ (Ahead of Node D at $x = 750\text{ m}$)
- The legacy simulation uses `NOMINAL`, `PRE_CLEARANCE`, `EMERGENCY_CORRIDOR` and `CAUTION_RECOVERY`. Read its kinematic snapshot with `GET /api/v1/corridor/vms`. Drivers receive a priority-vehicle notice and a reminder to follow signals and officer directions.

### Dispatch advisories by zone (T76)

`GET /api/v2/dispatch/advisories?zones=node_a` returns the complete active simulator snapshot for one zone. Pass comma-separated zones A–D using IDs `node_a` through `node_d`. A SUMO-backed PREPARE or ACTIVE local reservation publishes its incoming/outgoing road edges, opaque mission ID, route version, severity and UTC validity interval in epoch seconds. A T74 turn deferral includes its SUMO movement and separate deadline. Clients replace their subscription view when the snapshot changes. A new publisher instance starts a new revision sequence.

A mapped, upcoming turn can also publish a `NOTICE` with a fresh simulated GPS fix, fresh SUMO traffic evidence and an upper ETA inside the planner's local horizon. This permits an arrival notice at node B while the signal stays on its ordinary program.

An optional `advisory_alternatives` field on the existing plan event supplies observations keyed by the affected incoming road edge. For a suggested link leaving node B, the input could contain the following object. Supply the actual SUMO observation time in `observed_at`.

```json
{"e_3t2_1":{"edge_id":"e_conn_caothang_hv","observed_at":100,"queued_vehicles":5,"arrivals_upper":3,"diversion_upper":4,"storage_vehicles":40,"exit_open":true}}
```

The publisher checks the directed turn, access dimensions, closure, exit status, observation age and capacity for existing, expected and diverted traffic. A suggested link expires with its evidence. Cancellation and rerouting withdraw the old mission advisories during the dispatch update. The UI removes expired notices on a local timer and clears them when the mock feed goes offline.

Open **Dashboard → 2D Corridor Map & Timeline → HCMC routes** to select a mock map zone. **Digital Twin → Single view** shows the corresponding LED boards. [T76 verification and limits](../docs/v2/task-reports/T76.md)

---

## 8. ESP32 Physical Testbench Integration (Task 54 VERIFIED)

Managed via `controller/hardware/esp32_bridge.py` and `testbench_cli.py`:
- **Dual Mode Bridge:** Auto-detects connected serial ports (`COMx` or `/dev/ttyUSBx`) at 115200 baud. If no physical microcontroller is detected, seamlessly switches to `VirtualESP32Emulator` to ensure continuous zero-dependency development and automated test passing.
- **Hardware-in-the-Loop Protocol:** Translates software phase states into binary frames driving 24 independent physical LED channels across Nodes A–D via three 74HC595 shift registers.
- **Safety Interlocks:** Synchronously monitors hardware MMU conflict trips and watchdog status (INV-06 timeout at 2.0s).

---

## 9. Explainable AI Decision Audit (Task 42 VERIFIED)

Managed via `controller/audit/decision_audit.py`:
- **Real-Time Mathematical Traceability:**
  Every automated phase intervention is recorded with an immutable audit log detailing:
  - $\Delta t_{\text{trigger}} = \text{ETA}_{\text{EV}} - \hat{T}_{\text{clear}} - T_{\text{trans}} - T_{\text{buf}}$
  - SHAP/Feature attribution weights: Queue Length ($45\%$), Motorcycle Ratio ($25\%$), Upstream Inflow ($18\%$), Weather/Friction ($12\%$).
  - Natural language decision narrative: English and Vietnamese human-readable explanation.
  - Zero-Trust MMU verification stamp.
- **REST Endpoints:** `/api/v1/audit/decisions`, `/api/v1/audit/summary`, `/api/v1/audit/explain`.

### Offline HCMC corridor graph (T64)

`POST /api/v2/routing/corridor` accepts the T63 route coordinates, vehicle dimensions,
route version and optional `buffer_m` (default 250, range greater than 0 through 10,000 m).
The scene is the snapped destination of the selected leg. The dashboard exposes two
fixture legs under **2D Corridor Map & Timeline → HCMC routes**.

The GeoJSON FeatureCollection includes directed edges, junctions, known crossings, the pickup
point and clipped approach/egress lines. Edge roles can overlap. Route order is zero-based.
The approach search runs backward through feasible turns and the exit search runs forward
from the arriving edge. Both accumulate road distance and exclude immediate same-way U-turns.
The response includes complete alternative edge paths, legal fixture movements and a
directed GIS-to-SUMO lookup (`null` for unmapped roads). A controllable movement requires
a signal in both the road fixture and the bundled SUMO connection.

Storage is a static estimate of queued passenger cars using 7.5 m of road per car per lane.
Traffic state is `UNKNOWN`. Camera flags describe fixture coverage. Missing crossing
inventories and scenes without a feasible exit are recorded in `manual_review`.
Scene snaps over 50 m are flagged for review. Each export carries its build timestamp,
fixture mode, graph version and attribution.

---

### Dispatch ETA and clearance forecast (T71)

`POST /api/v2/dispatch/missions/{mission_id}/forecast` returns advisory timing for each directed edge and its downstream junction on the active leg. Send the current `route_version`, the signal transition duration and an operator-selected buffer in seconds. A conflicting version, an edge outside the route, an expired reservation or an inactive mission returns HTTP 409.

Each upcoming edge reports seconds from the response's Unix `as_of` time to edge entry and junction arrival, with lower and upper arrival estimates. A GPS fix expires after 15 s. Edge travel times expire after 30 s and traffic observations after 10 s. Camera IDs refer to the T69 catalog. Camera photos and replay clocks cannot establish a current phase-specific clearance bound. An observed stationary stream without a fresh travel-time estimate leaves arrival at that junction and later arrivals unknown.

For a local example, configure the demo operator key under [Mission safety](#mission-safety-and-recovery-t78), start the API on port 8000 and run this PowerShell block. It uses the public coordinates in the offline graph and supplies a simulated queue measurement.

```powershell
$base = 'http://localhost:8000/api/v2/dispatch/missions'
$post = @{ Method = 'Post'; ContentType = 'application/json' }
$dispatch = '/api/v2/dispatch/missions'
$mission = '{"origin":{"lat":10.776889,"lon":106.700806},"scene":{"lat":10.757766,"lon":106.659632}}' | python -m scripts.dispatch_request $dispatch --body - | ConvertFrom-Json
$sample = @{ timestamp = $mission.created_at; queue_length_m = 10 }
$edge = @{ plan_id = 'NODE_A_EB_THROUGH_90S'; history = @($sample) }
$query = @{ route_version = $mission.route_version; source = 'SUMO'; transition_s = 6; buffer_s = 3; edges = @{ e_ntmk_1 = $edge } }
$forecast = Invoke-RestMethod @post -Uri "$base/$($mission.mission_id)/forecast" -Body ($query | ConvertTo-Json -Depth 8)
$forecast.edges[0] | Select-Object edge_id, eta_lower_s, eta_s, eta_upper_s, trigger_in_s, clearance
```

`trigger_in_s = eta_lower_s - clearance.upper_s - transition_s - buffer_s`. A negative value means the recommended start time has passed. Unknown clearance leaves the deadline null. The 25 s nominal planning allowance cannot authorize a trigger. To replay a SUMO history, map simulation seconds to the mission's Unix clock while preserving the sample cadence. Optional edge inputs include a T69 `camera_id` or `travel_time` with `seconds`, `uncertainty_s` and Unix `observed_at`. The response identifies the basis used on each upcoming edge. [Calibration and test results](../docs/v2/task-reports/T71.md)

### Rolling dispatch plan (T72)

Creating a V2 mission returns a `plan` that monitors the complete active route, scene approaches and egress, feeders and downstream exits from T64. `GET /api/v2/dispatch/missions/{mission_id}/plan` reads the current schedule. GPS, lifecycle, confirmed route changes and plan reads reevaluate the schedule. The planner shares the V2 service's in-memory, single-process lifetime.

`POST /api/v2/dispatch/missions/{mission_id}/plan` accepts a full evidence snapshot. Copy `route_id` and `route_version` from the current plan and send an increasing integer `event_seq` for that route. Use T71 edge inputs and timestamped side-queue counts keyed by the affected route edge. Timestamps use Unix seconds. Retrying the same sequence and body preserves its original expiry. Older sequences, changed bodies at the same sequence and superseded routes return HTTP 409.

| Edge state | Meaning |
| --- | --- |
| `MONITORING` | The edge is watched. The reason identifies missing evidence, distance, cross-street pressure or another reservation owner. |
| `PREPARE` | A local window passed the advisory Safety Gateway checks and its T71 deadline is within 10 s. |
| `ACTIVE` | The deadline is due and a local tentative reservation is valid. This state describes the schedule. Signal color is unobserved. |
| `RELEASE` | The vehicle passed, the evidence snapshot expired or the leg ended. A replaced route appears under `previous_route`. |

The moving horizon uses 750 m and 45 s. A signed T71 deadline, a fresh side-queue observation below half the side street's storage, and a positive service opportunity are required for a reservation. The planner also checks the ETA interval width against the time horizon. `expected_benefit_s` estimates how much queue service could finish before the earliest arrival after the transition. Actual travel-time savings require a separate evaluation. `confidence` identifies the clearance evidence tier. Each reservation publishes its absolute expiry. The default event TTL is 10 s and fresh data or an earlier lifecycle deadline can shorten it.

To inspect an active window, start the local API and run this PowerShell example with the public simulation fixture.

```powershell
$dispatch = '/api/v2/dispatch/missions'
$mission = '{"origin":{"lat":10.776889,"lon":106.700806},"scene":{"lat":10.757766,"lon":106.659632}}' | python -m scripts.dispatch_request $dispatch --body - | ConvertFrom-Json
$uri = "$dispatch/$($mission.mission_id)"
$gps = '{"lat":10.77378202,"lon":106.69186308,"speed_kmh":40}' | python -m scripts.dispatch_request "$uri/gps" --body - | ConvertFrom-Json
$stamp = $gps.current_gps.timestamp
$evidence = @{
    route_id = $gps.plan.route_id; route_version = $gps.plan.route_version; event_seq = 1
    source = 'SUMO'; transition_s = 6; buffer_s = 3; ttl_s = 8
    edges = @{ e_ntmk_1 = @{
        plan_id = 'NODE_A_EB_THROUGH_90S'; history = @(@{timestamp = $stamp; queue_length_m = 25})
        travel_time = @{observed_at = $stamp; seconds = 114; uncertainty_s = 2}
    } }
    side_queues = @{ e_ntmk_1 = @{observed_at = $stamp; queued_vehicles = 1; storage_vehicles = 10} }
}
$lanes = @{}
$batch = @{}
foreach ($i in 0..2) {
    $lane = "edge_a_to_b_$i"
    $lanes[$lane] = @{stock = @{car = 3; motorcycle = 4}; queued = @{car = 2; motorcycle = 3}; arrivals_upper = @{car = 1}; previous_departures = @{car = 4; motorcycle = 1}; entry_free_m = 100}
    $batch[$lane] = @{}
}
$batch['edge_a_to_b_0'] = @{car = 4; emergency_ambulance = 1}
$evidence.downstream = @{e_ntmk_1 = @{to_edge = 'e_3t2_1'; profile = 'SUMO_SPILLBACK_SINGLE_FILE_V1'; observed_at = $stamp; window_s = 60; coverage = 'FULL'; exit_open = $true; lanes = $lanes; turn_batch = $batch}}
$plan = $evidence | ConvertTo-Json -Depth 8 | python -m scripts.dispatch_request "$uri/plan" --body - | ConvertFrom-Json
$plan.edges | Where-Object edge_id -eq 'e_ntmk_1' | Select-Object state, deadline_at, reason, expected_benefit_s, confidence, reservation
```

The regression suite exercises the four states, rerouting and simultaneous claims. [T72 report](../docs/v2/task-reports/T72.md)

### Downstream storage and discharge (T73)

Each movement in the mission plan carries a `downstream` assessment. In the dashboard, open **2D Corridor Map & Timeline → HCMC routes → Downstream storage forecast**, enter the dispatch mission ID and load a snapshot. The table shows remaining receiving space in queued-car equivalents, the background queue forecast in vehicles, its time horizon and the decision reason. Load another snapshot after a new observation.

Submit storage evidence under the incoming route edge in the existing plan event. `to_edge` must be the following directed edge on the current route. Use the SUMO lane IDs and lengths from the mapped network. The optional `downstream` field also accepts older clients that omit observations. Those missions continue monitoring until receiving space is known. See the PowerShell example above.

| Input | Interpretation for the spillback simulation fixture |
| --- | --- |
| `stock`, `queued` | Counts by vehicle type for each receiving lane. Stopped vehicles are a subset of stock. |
| `entry_free_m` | Contiguous vacant length at the lane entrance at `observed_at`. |
| `arrivals_upper` | Scenario upper bound on competing inflow during the next `window_s`, excluding the proposed turn batch. |
| `previous_departures` | Observed departures during the preceding window of equal length. |
| `turn_batch` | Full upper-bound release cohort assigned to each legally reachable receiving lane, including the priority vehicle where applicable. Supply an empty histogram for a lane with an observed zero allocation. |
| `coverage`, `exit_open` | Full visibility requires observations of every lane on the receiving link. An unknown exit condition withholds a reservation. |

`{ }` represents a known empty histogram. Missing measurements retain unknown status. Supported classes are motorcycle, car, SUV (`suv`), bus, truck and `emergency_ambulance`. Counts and standing lengths use separate units. Freshness is limited to 10 s and the window must cover the proposed service and transition. A fresh, edge-matched T69 camera ROI can supply visible counts and occupancy. Its spatial coverage is partial for this model.

The queue and stock forecasts use the background arrivals bound and capped recent discharge. The response also includes the stock if the entire proposed batch enters and the queue if that batch stops. Admission reserves room for all competing arrivals and gives zero credit for predicted departures. Actual signal service remains subject to T72 and the Safety Gateway. [T73 evidence and calibration](../docs/v2/task-reports/T73.md)

### Turn-specific inflow gating in SUMO (T74)

At node A the fixture can defer the south-to-east turn into `edge_a_to_b` for the first 6 s of a 20 s south green. The south-to-north movement keeps its green and the turn receives the remaining 14 s. The fixture program uses 4 s yellow, 3 s all-red and a 112 s cycle. The SUMO runner resolves link indices from the generated network and submits the complete cycle and its conflict matrix to the Safety Gateway before replay.

`POST /api/v2/dispatch/missions/{id}/plan` accepts an optional `inflow_gate` alongside the T72 event. Supply a SUMO observation of program `SUMO_A_PROTECTED_APPROACHES_V1`, its `observed_at`, the south `service_start_at` (both mission-clock seconds), `phase`, elapsed all-red seconds, oldest feeder wait, an upper arrival count and a lower service rate in vehicles/s. The event also requires explicit pedestrian clearance, priority clearance, alternate access and open egress, a fresh T72 side queue on the approach, a local lease and two T73 windows covering A→B and B→C. The replay constructs a complete request from a vehicle trace. [Runnable example](../simulation/experiments/evaluate_inflow_gate.py)

Read `inflow_gate` and `gate_history` from the plan response. `DEFER_TURN` includes the movement, reason and fixed start/end. `BLOCKED` withholds the requested delay, `RELEASE` hands the movement back to its normal program, and `NOMINAL` indicates ordinary service. The planner keeps the latest 32 distinct decisions per mission in memory. A retry retains the original deadline. The isolated SUMO replay applies a granted duration once. [Policy and observation schema](scheduler/inflow_gating.py) · [Measured effects and reproduction](../docs/v2/task-reports/T74.md)

### Rolling downstream discharge and feeder gating in SUMO (T75)

At a protected service boundary, the isolated runner passes a T74 gate decision and observed receiving space to `joint_drain_gate.choose`. It considers up to four combinations of 0 or 6 s of additional B discharge and 0 or 6 s of turn deferral at A. At the next boundary it uses new vehicle observations. An expired turn grant cannot carry over and a downstream green that has ended cannot restart. The runner checks each complete phase plan through the Safety Gateway before SUMO executes it. [Controller](scheduler/joint_drain_gate.py) · [SUMO adapter](../simulation/experiments/evaluate_joint_drain_gate.py)

The search ranks feasible actions by their worst 60 s cost under early and late side arrivals. The cost includes EV and civilian stopped time, physical spillback, extended holds and signal switches. Each decision records the source time, candidate masks, forecast costs, selected action and fallback reason. On timeout, the controller returns to the reviewed T74 policy. When every candidate is vetoed, it issues no new override. The two comparison policies use the ordinary downstream split with either nominal feeder service or the bounded T74 gate.

```powershell
$env:SUMO_HOME = (Resolve-Path .venv/Lib/site-packages/sumo).Path
python -m simulation.experiments.evaluate_joint_drain_gate --sumo "$env:SUMO_HOME/bin/sumo.exe" --netconvert "$env:SUMO_HOME/bin/netconvert.exe"
```

The command prints a JSON report for all seeds, profiles and policies. The optional `--output` argument saves it to a file. [T75 measurements and limitations](../docs/v2/task-reports/T75.md)

### Corridor readiness and operator handover (T77)

Read `GET /api/v2/corridor/readiness/{mission_id}` or the `readiness` field on a dispatch plan. On the HCMC routes map, open **Corridor readiness and handover**, enter the dispatch mission ID and select **Monitor readiness**. The table follows the remaining directed leg and shows each segment's state, reason, source and observation time. Only a whole-corridor `READY` result carries an expiring `OPERATOR_REVIEW` proposal.

Submit observations through the existing versioned `POST /api/v2/dispatch/missions/{mission_id}/plan` event. Each event is a complete snapshot. For a turn, supply the T73 downstream window including an emergency ambulance in the lane-specific turn batch. Add a `readiness` object keyed by directed GIS edge ID. This abbreviated example constructs one entry in PowerShell for the protected west approach at A.

```powershell
$stamp = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000.0
$roi = @{start=0; end=1; visibility='CLEAR'; confidence=0.95; obstruction_clear=$true; queue_m=0; occupancy=0.12}
$phase = @{signal_id='node_a'; program_id='SUMO_A_PROTECTED_APPROACHES_V1'; from_edge='edge_west_to_a'; to_edge='edge_a_to_b'; protected_green=$true; conflicts_red=$true; pedestrian_clear=$true; valid_until=$stamp+5}
$evidence.readiness = @{e_ntmk_1=@{observed_at=$stamp; regions=@($roi); phase=$phase}}
```

The region extents are fractions of distance along the edge. The observation timestamp covers its regions and phase or terminal measurement together. This fixture requires continuous coverage from 0 to 1, confidence of at least 0.8, no observed obstruction or queue, and occupancy of at most 0.2 in every region. A terminal observation supplies `terminal_stop_before_junction` and `terminal_free_m` for the stopping place. A snapshot from a configured camera can establish partial visibility. A lost camera produces an unknown segment.

Readiness requires two successive observations with advancing segment and, for turns, downstream timestamps. Read requests and retries add no observations. Evidence expires at the earliest applicable phase, downstream, GPS, mission, event or ten-second observation deadline. Entering another edge or approaching within 50 m of its downstream end starts an arrival recheck. Passed segments are released. These thresholds apply to the isolated fixture. The simulation proposal asks an operator to review the evidence and does not grant right of way. [Verification report](../docs/v2/task-reports/T77.md)

### Mission safety and recovery (T78)

Run the demo API with one worker. Generate a random operator key in a local PowerShell session before starting the API, and give the local operator client the same environment through the parent process. The following command sets the key in that session.

```powershell
$env:CLEARWAY_DEMO_OPERATOR_KEY = python -c "import secrets; print(secrets.token_hex(32))"
```

The operator client signs the HTTP method, path, exact body digest, idempotency key, timestamp and nonce for the current server instance. Use a fresh signature for each retry and keep the same idempotency key when retrying mission creation. Missing credentials disable privileged access. Each signed request is valid for 30 seconds. A single operator credential allows 120 accepted requests per 30 seconds. Cancellation has a separate allowance so telemetry traffic cannot exhaust it. Mission writes, private mission reads, rerouting and LED emulator commands require this role. Operational plan and readiness views remain available to observers. Authentication decisions are recorded under the `clearway.dispatch.access` logger. A signed `GET /api/v2/dispatch/security/audit` returns the 256 most recent access decisions in the current process. [Local client](../scripts/dispatch_request.py)

Only the server's `SAFETY_MODE=SIMULATION` with `SIMULATION_ONLY=true` enables control. `OBSERVE` and `REPLAY` allow inspection. The HTTP hardware bridge is restricted to the emulator. Synthetic junction timings are loaded per node from the bundled SUMO network. A restarted signal emulator starts in all-red clearance. Withdrawn and expired overrides rejoin the nominal program through the gateway. The mission plan lists passed and remaining links under `link_recovery`. A fresh simulated arrival fix within 50 m of the destination is required to end a passing leg. Cancellation releases outstanding reservations immediately. [Verification and scope](../docs/v2/task-reports/T78.md)

## 10. V2X Cryptographic Security & Anti-Replay

Managed via `controller/security/`:
- **STRIDE Threat Modeling:** Systematic mitigation against Spoofing, Tampering, Repudiation, Information Disclosure, Denial of Service, and Elevation of Privilege.
- **HMAC-SHA256 Authenticity:** Every priority preemption request emitted by emergency vehicles is signed with a dynamic HMAC token.
- **Anti-Replay Nonce Window:** Rejects priority messages with timestamps drifting $> 2.0\text{s}$ or repeated nonces to prevent replay attacks.
