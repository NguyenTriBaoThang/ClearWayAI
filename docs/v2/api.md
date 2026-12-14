# Dispatch API and state machine

The camera observation endpoint returns `congestion.reason`, `uncertainty` and `switch_margin` in occupancy units. Unclassified frames return UNASSESSED and null margin. For fresh field samples `fresh_for_s` gives the remaining lifetime at response time. Replay uses media time. Stale samples must hide the preview and readings. See the [T90 comparison](task-reports/T90.md).

Use one local FastAPI worker on 127.0.0.1:8000. The [interactive reference](http://127.0.0.1:8000/docs) and [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) describe REST bodies and response schemas. WebSocket subscription and operator signing are described below. The paths in this table are relative to /api/v2. Signed operations require the local demo operator. Signed writes also require simulation capability.

| Method and path | Access and result |
| --- | --- |
| GET /dispatch/security/context | Instance ID, mode and server time for signing |
| GET /dispatch/security/audit | Signed. Recent in-memory access decisions |
| GET /dispatch/console | Required mode query, OBSERVE, REPLAY or SIMULATION. Returns graph, vehicles and operator availability |
| POST /dispatch/console/missions | Signed. Create a simulation with an Idempotency-Key and a feasible route |
| GET /dispatch/console/missions/{mission_id} | Signed SIMULATION. Resume the latest mission, including after a restart with the same journal |
| POST /dispatch/console/missions/{mission_id}/{action} | Signed. Use the latest revision, route_id and route_version |
| POST /dispatch/console/arbitration/review | Signed SIMULATION. Propose an atomic schedule for two or three requests |
| POST /dispatch/console/arbitration/approve | Signed SIMULATION. Consume one proposal and run the reviewed SUMO scenario |
| GET /dispatch/missions | Signed. List demo missions |
| POST /dispatch/missions | Signed. Lower-level creation with origin, scene and optional hospital |
| GET /dispatch/missions/{mission_id} | Signed. Mission details |
| POST /dispatch/missions/{mission_id}/transition | Signed. Request an allowed target_status |
| POST /dispatch/missions/{mission_id}/confirm-patient-pickup | Signed. Advance to the hospital leg |
| POST /dispatch/missions/{mission_id}/cancel | Signed. Cancel and release |
| POST /dispatch/missions/{mission_id}/gps | Signed. Submit a simulated fix |
| POST /dispatch/missions/{mission_id}/forecast | Advisory ETA and clearance windows |
| POST /dispatch/clearance-window | T92 read-only SUMO interval, uncertainty checks, feature contributions and preparation deadline |
| GET /dispatch/missions/{mission_id}/plan | Simulation capability. Refresh the planner and simulated advisories |
| POST /dispatch/missions/{mission_id}/plan | Signed. Submit a versioned PlanEvent |
| GET /corridor/readiness/{mission_id} | Simulation capability. Segment evidence, expiry and handover proposal |
| GET /dispatch/advisories | Required zones query, comma-separated node_a through node_d. Local mock feed |
| GET /dispatch/advisories/citizen | Read-only simulation with a single required zone and optional private example |
| POST /routing/route | Directed graph route between coordinates |
| POST /routing/compare | Reproduce distance, free-flow, traffic-aware and alternative routes on a simulated directed graph |
| POST /routing/corridor | Corridor geometry, storage and scene buffer |
| POST /routing/match | Match a GPS point to the graph |
| POST /routing/reroute | Signed. Review a route change |
| GET /routing/graph/attribution | Graph provenance |
| GET /cameras | Registry, rights and [per-source health](camera-source-report.md). No frame requests |
| GET /cameras/{source_id}/health | Latest check, coverage, freshness, error, retry delay and last successful frame metadata. No frame requests |
| GET /cameras/{source_id}/observation | Latest eligible sample. Optional include_preview requires preview permission |
| POST /cameras/{source_id}/roi-preview | Validate a preview-only ROI draft against the active version and export T67 annotations |
| POST /cameras/{source_id}/shadow | Simulation capability. One local paired SUMO job at a time |
| GET /shadow/status | Public pilot status, read-only flag, shadow instance ID and provider health. No provider poll |
| GET /shadow/{kind}/sample | Shadow operator signature and server OBSERVE. One authorized camera, phase or gps aggregate |
| GET /shadow/audit | Shadow operator signature. Up to 256 recent sanitized request decisions |

## Shadow pilot

These three reads accept no query or body. Use a separate `CLEARWAY_SHADOW_OPERATOR_KEY` and the instance ID from `/shadow/status` with the signature format below. The [pilot protocol](shadow-pilot.md) describes approval, retention and revocation. Validated samples follow [shadow.v1](../../packages/shared/schemas/ShadowObservation.json). A successful response wraps the sample in `{status, sample}`. A missing grant returns 403, early polling returns 429 and rejected upstream data returns 502. Mock results never set CONNECTED.

## SUMO clearance forecast

POST `/api/v2/dispatch/clearance-window` accepts the following replay request. Times are in simulation seconds. This endpoint is read-only.

```json
{
  "source": "SUMO", "link": "408246393#5", "as_of_s": 8,
  "replay_seed": 92031, "gate_hold_s": 24, "drain_green_s": 34,
  "coverage_pct": 90, "eta_lower_s": 25, "eta_upper_s": 35, "buffer_s": 3
}
```

Choose an evaluation seed from 92031 through 92050, a gate hold of 0 or 24 seconds, a drain green of 16 or 34 seconds and coverage of 80, 90 or 95 percent. For a custom SUMO observation omit `replay_seed` and provide `drain_delay_s` (0, 4 or 8) and five `history` rows with the T91 fields `t`, `upstream_count`, `vehicles`, `stopped`, `storage`, `downstream_storage`, `motorcycles`. Timestamps must be 3.5, 4.5, 5.5, 6.5 and 7.5. The model only supports the 8 s decision. The request supplies the ETA range.

For seed 92031 above, the 90% interval is 14.23–18.01 s. The signed `trigger_in_s` is 3.99 s, so `deadline_s` is 11.99 on the simulation clock. The phase delay is already included. `latest_estimate_s` shows sensitivity to the opposite interval endpoints. Only the earlier deadline is used. `clearance.explanation` includes the phase, startup and service contributions and the conformal radius. `confidence.level` is a marginal coverage target across comparable runs. It cannot certify an individual outcome.

Stale, missing or out-of-range observations, a historically censored plan or incompatible model artifacts return UNKNOWN with a reason and null deadline. Malformed requests return 422 and a missing or unverifiable replay returns 503. [T92 results](task-reports/T92.md)

## Traffic scenarios

Send the `input` object in the [local replay](task-reports/T93-routing.json) to `POST /api/v2/routing/compare`. Supply junction IDs `start`, `destination`, a clock in seconds `as_of` and a directed edge map `traffic`. Vehicle width and height default to 2.1 and 2.8 metres. Unknown IDs return 422. No feasible route returns 404. A missing alternative returns null. The endpoint is read only.

An edge sample requires `observed_at` on the same clock. Accept `aggregate_s` with `aggregate_usable=true` and `aggregate_samples >= 3` up to 30 seconds old, then try `simulated_kmh`, then bounded free flow. A speed below 1 km/h without a usable aggregate blocks the edge. Optional `uncertainty_s` sets a symmetric margin for measured or simulated travel. Remaining storage `storage_free` ranges from 0 to 1. Zero blocks the edge. Explicit `closed` and final-link `scene_access=false` remain exclusions until the snapshot changes. Final-link `access_delay_s` adds time. Storage penalties affect cost only. The forecast accepts `edges[edge_id].traffic` instead of a camera or travel time and returns `travel_components`. On match and legacy reroute requests, optional `heading_deg` is clockwise from north in [0,360).

For a signed simulation mission, send `node_id` and an optional complete `traffic` snapshot with `check`. Use Unix seconds here. Omitting traffic keeps the prior snapshot and an empty map clears it. Read `route_review` from the response. Two matching checks less than 15 s apart request approval for an off-route fix or at least 10% lower cost. A blocked or expired route can request immediate review. Send `approve` with the latest revision and route identifiers, without new traffic or position. Changed conditions or a stale fix require a new check. [T93 evidence](task-reports/T93.md)

## Camera wall

`GET /api/v2/cameras` reports an optional `public` object with latitude, longitude and an information page. These values come from the T65 portal registry or explicit publication fields on a grant. The project replay has a clip checksum and no geographic position. `registered_edge` and `registered_direction` describe the reviewed assignment. `coverage_status` requires a usable matching frame. The catalog never initiates image acquisition.

`POST /api/v2/cameras/{source_id}/roi-preview?version=1` validates a geometry object containing `road_surface`, `stop_line`, `downstream` and `static_masks` in native pixel coordinates. Supply the source's current ROI version. The response includes a DRAFT annotation with existing pose boxes for the T67 editor. A source without display rights returns 403. A missing or changed active review returns 409. Invalid polygons or out-of-bounds points return 422. Validation does not update the server profile or change traffic measurements.

## Camera ground layer

`GET /api/v2/cameras/{source_id}/observation` includes `ground_layer`. Keep the source ID, mode and ROI version from the same response. Sample again only after `sample_after_ms` when present, otherwise follow `retry_after_s`. The server enforces grant intervals and cache lifetime. Subtract transport time from `fresh_for_s` before drawing a field sample.

For `TRACKING`, the plane is `CAMERA_LOCAL_M`. The boundary, masks, stop line and ordered track points are in metres in the survey's own axes. Each ID is scoped to a source and continuous session. The array `times_s` matches the points. Its final timestamp equals `clock_s` in UTC epoch seconds for video or media seconds for replay. No wall clock ties a replay to SUMO. `check_rmse_m` measures held-out calibration error. `radius_m` estimates sensitivity to pixel quantization plus worst checkpoint error. Detection confidence comes separately from `traffic_observation.mean_confidence`.

`WAITING` requires consecutive frames. `BLOCKED_DATA` indicates missing registration or timestamps. `AGGREGATE_ONLY` covers snapshots and restricted display rights. Use only eligible ROI aggregates in these states. Clear all readings on `STALE`, `OCCLUDED` or `UNAVAILABLE`. The observation layer cannot modify dispatch or signal plans. [Tests and limits](task-reports/T101.md)

## Citizen advisories

Use `GET /api/v2/dispatch/advisories/citizen?zone=node_b` with one of `node_a`, `node_b`, `node_c` or `node_d`. The no-store snapshot contains the publisher instance, revision, UTC epoch time, source, mode and visible events. The server applies the existing movement, capacity, competing access and expiry checks before projecting the feed. The event field `mission_id` is a publisher-scoped alias derived with a process-local key. The original mission ID, coordinates, scene, hospital, vehicle, patient and operator records are excluded. Only segment IDs and an optional checked link describe the road location.

Use `demo=true` with `zone=node_b` for an isolated `CITIZEN_DEMO` example. It has its own instance and clock origin. The mock browser RSU creates subsequent revisions locally. The normal `DISPATCH_VMS` receiver rejects example frames. Both use `SIMULATOR_MOCK` mode. The 30-second validity of the example and the separate 10-second diversion validity are display deadlines in a simulation. They do not predict street clearance. No endpoint here sends a radio message or a third-party notification.

The OBU polls roughly once a second. It accounts for delivery time, rejects retired publishers and late snapshots, and clears its display on a failed fetch or disconnection. A fresh subscription reads a complete snapshot. The sign and the leading notice show the same route version and event sequence. Warnings take precedence over notices in the same zone. [Demo and verification](task-reports/T99.md)

## Feeder diversion checks

Include `feeder_studies` in a signed `POST /api/v2/dispatch/missions/{mission_id}/plan` event with `source` set to `SUMO`. Each key is an incoming priority route edge. Keep the current route ID and version, increment the event sequence and include the normal ETA and junction observations. This example uses the Bến Thành to Lý Thường Kiệt demo leg. Replace sample times with the current simulated Unix clock.

```json
{
  "feeder_studies": {
    "e_3t2_1": {
      "approach": "e_hv_1",
      "feeder": "e_conn_caothang_hv_rev",
      "destination": "n_choray",
      "parallel": ["e_hv_2"],
      "diversion_upper": 4,
      "oldest_wait_s": 5,
      "service_vps_lower": 0.5,
      "loads": {
        "e_conn_caothang_hv_rev": {"observed_at": 100, "queued": 3, "stock": 5, "arrivals_upper": 4, "storage": 20, "exit_open": true, "emergency_access_clear": true},
        "e_hv_2": {"observed_at": 100, "queued": 3, "stock": 5, "arrivals_upper": 4, "storage": 20, "exit_open": true, "emergency_access_clear": true}
      }
    }
  }
}
```

Counts are vehicles. Stock includes the queue. The feeder arrival bound includes eligible vehicles, while parallel arrivals exclude the proposed diversion. Use a conservative service rate in vehicles per second. Supply a sample less than 10 s old for the feeder and every directed bypass edge. The plan row returns `feeder_review` with upper queue and wait estimates, free places, risk, reason and five compliance scenarios. A missing estimate stays null.

An active SUMO advisory window or reservation is required for publication. On the same incoming link a study takes precedence over the T76 single-link hint, even if the study fails. In the zone feed, only a current `alternative_link` authorizes displaying a suggested path. Use its `edge_ids` array for a reviewed bypass. Candidate IDs in `feeder_review` are diagnostic. Cancellation and route replacement withdraw old events. Check both notice and link expiry. [Replay and tests](task-reports/T95.md)

## Signed console example

Use [the setup instructions](operations.md) and a second terminal with the same key set securely. The helper obtains the server instance and signs the request. These coordinates are public demo graph points.

```powershell
$body = '{"mode":"SIMULATION","vehicle_id":"AMB-115","origin":{"lat":10.776889,"lon":106.700806},"scene":{"lat":10.762622,"lon":106.660172},"hospital":{"lat":10.757766,"lon":106.659632}}'
$body | python -m scripts.dispatch_request /api/v2/dispatch/console/missions --body - --idempotency-key exercise-001
```

Reuse a creation key only for the same payload. HMAC-SHA256 covers instance, method, path, body digest, timestamp, nonce and idempotency key. The client sends X-Dispatch-Time, X-Dispatch-Nonce and X-Dispatch-Signature. Use a fresh nonce and a timestamp within the 30 s window. The [helper](../../scripts/dispatch_request.py) and [access layer](../../apps/api/src/dispatch_access.py) define serialization. Never put the secret in a URL.

## Mission transitions

The console validates WGS84 points within 50 m of the demo graph. Its depart command passes through PREPARING and PARTIAL before PASSING. PARTIAL explicitly permits this isolated exercise with missing evidence. A mission status and a verified lane observation are different fields.

```text
RECEIVED -> PLANNED -> PREPARING -> PARTIAL -> PASSING
                ^                                |
                | pickup                         | arrive on leg 1
                +--------------------------- ON_SCENE
                                                 |
                       no hospital, recover -----+
                                                 v
PASSING on leg 2 -- arrive -----------------> RECOVERY -> CLOSED
```

Use depart and arrive for each simulated leg. Use check to submit the simulated node and approve to confirm a reroute. A scene-only exercise uses recover. A transport requires pickup before the second leg, then close after recovery. The cancel command needs a reason. The console stores a fixed cancellation event and discards free text. Never submit personal or clinical information. The [domain transition table](../../controller/mission/dispatch_mission.py) also allows READY, transitions between READY and PARTIAL, and BLOCKED recovery paths. CLOSED and CANCELLED are terminal. Expiry prevents further commands.

For [T96](task-reports/T96.md), keep sending the current revision, route_id, route_version and SIMULATION mode. These commands use the same signed console endpoint.

| Action | Effect |
|---|---|
| unavailable | Mark the current receiving node unavailable for this mission. At the scene this prevents pickup. During transport it withdraws the route, gate and notices. |
| destination | Supply a different demo `node_id`. At the scene this checks the path without starting transport. During transport it replaces the path from a recent simulated fix and increments the route version. |
| locate | Supply `node_id` for a simulated stop while on scene or held for a replacement. This updates GPS only. |
| pickup | Confirm explicitly from ON_SCENE after rechecking the stationary fix, availability and directed route. The console creates a new lock. |

The console arrive action simulates a stationary fix at the selected target. The lower-level transition endpoint requires separate GPS evidence. Both arrival and pickup require a stationary simulated fix within 50 m and younger than 15 seconds. A stale fix requires a new observation. No timer starts transport.

Read `plan.scene_zone` for the mock stop, source, mode, Unix `as_of`, directed approach and egress links, protected edges, and unavailable nodes. The two `legs` entries expose departure, arrival, elapsed travel seconds and reroute count. Missing travel intervals are null. The `dwell_s` clock runs from ON_SCENE until pickup or exit from that state, capped at mission expiry. These durations measure the exercise. A released plan retains its last path for audit.

## Multi-vehicle arbitration

Use the [console signature](../../scripts/dispatch_request.py) for both calls. The following review body defines simultaneous simulation requests at time zero. Tier 1 is the highest operator tier. Configure tiers according to the rules of the exercise. The API accepts no patient fields.

```json
{
  "mode": "SIMULATION",
  "max_wait_s": 60,
  "requests": [
    {"vehicle": "AMB-115", "approach": "WEST", "priority": 2, "expires_s": 90},
    {"vehicle": "AMB-339", "approach": "WEST", "priority": 1, "expires_s": 90},
    {"vehicle": "FIRE-01", "approach": "SOUTH", "priority": 3, "expires_s": 90}
  ]
}
```

Use distinct IDs from the example, one of WEST, EAST, SOUTH or NORTH, a priority from 1 to 3 and an expiry from 0 to 300 simulation seconds. A request with `cancelled: true` or zero expiry receives no slot. The service start limit is 0–60 seconds. A review supersedes the previous proposal for that worker, including when the new result is BLOCKED or RELEASED. Cancellation before execution requires a fresh review.

Only AWAITING_APPROVAL returns a `proposal_id`. Submit that ID and `mode` to approve within 30 wall-clock seconds. The server checks the generated schedule again and consumes the token once. A stale proposal or verification failure returns 409. Missing local tools return 503. COMPLETED includes per-vehicle staging and SUMO time loss, delay spread and checked signal steps. This [isolated exercise](task-reports/T97.md) leaves individual dispatch missions unchanged. Their own readiness snapshots can return BLOCKED with `MISSION_CONFLICT` while another handover has a valid claim.

## Dispatch recovery

The local API runs with one worker and lifespan enabled. `CLEARWAY_DISPATCH_JOURNAL` selects the SQLite file. The default is `.clearway/dispatch.sqlite3` relative to the API working directory. Use local private storage. A second writer, a corrupt latest checkpoint or an incompatible graph prevents startup. Keep a consistent backup with the worker stopped. The append-only journal contains simulated positions and operator audit events in clear text and has no automatic retention policy.

Retry creation with the same signed `Idempotency-Key` and request data. Use a fresh nonce and signature per retry. A console mutation binds to the current revision and route. An old revision receives HTTP 409. For GPS submissions include `observed_at` in Unix seconds to deduplicate identical observations. A conflicting fix at the same timestamp is rejected. A plan event includes `event_seq` per route and `ttl_s` up to 30 seconds. Optional `issued_at` starts that TTL at the sender. Legacy clients start it at receipt. Repetition cannot extend the deadline.

After restart, obtain the new instance ID, authenticate again and resume by ID. Check the current junction with `check` or refresh a scene stop with `locate`. An expired lock still needs a new review. Sequence watermarks and passed segments survive. Old observations, GPS, handovers, VMS notices and proposals do not authorize action. The last signed subscriber disconnecting invalidates active plan evidence. Resume from a full snapshot and submit new observations with a higher sequence.

The plan's `watchdog` reports the fault, fallback, GPS, evidence and per-camera provenance. Authorized read-only observations can be `OBSERVED`. A recorded clip is `REPLAY`. Demo locations and SUMO events are `SIMULATED`. Missing or stale inputs are `UNKNOWN`. The fallback field describes the isolated simulation policy. A failed simulator has no verified result.

For the emulator only, use a signed POST to `/api/v1/hardware/command` with `{"command":"EMERGENCY_STOP"}`. The emulator defaults to red on every lamp with the strobe off. It ignores normal output changes until a signed `RESET_FAULTS`. The latch survives API restart with the same journal. [Fault matrix and limitations](task-reports/T98.md)

## Realtime subscription

Subscription requires simulation capability because each snapshot refreshes a simulated plan.

Connect to /ws/v2/dispatch/{mission_id}. Send signed fields in the first JSON message within five seconds, using method WS and an empty body digest. Each connection starts with version 1, sequence 1, event snapshot and a complete data object. A mission or plan packet follows about once a second. A gap, disconnect or four seconds without updates marks the display stale. The browser retries after two seconds and checks a new snapshot. Close codes 4403 and 4404 indicate denied access and missing mission.

HTTP 401 indicates invalid credentials, 403 unavailable capability or preview permission, 404 unknown resource, 409 stale revision or conflict, 422 invalid input, 429 a rate or concurrency limit, and 503 missing runtime prerequisites. Check the response detail before retrying. [Console router](../../apps/api/src/routers/command_center.py) · [Frontend transport](../../apps/web/src/features/dispatch/transport.ts) · [Verified flow](task-reports/T82.md)
