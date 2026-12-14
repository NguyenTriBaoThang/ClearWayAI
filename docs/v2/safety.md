# Safety and deployment modes

The release proposal is scoped to a local demonstration. UI modes select a view. They do not grant server capabilities. No tested mode authorizes a public signal change.

| Surface | Source and effect | Access and limit |
| --- | --- | --- |
| T84 portable demo | Static B2 and B4 SUMO samples, separate project-owned camera clip | Local HTML, no API or hardware |
| OBSERVE | Camera catalog and eligible observations | Read-only. Preview requires explicit permission |
| T103 shadow pilot | [Aggregate camera, phase and scoped GPS observations](shadow-pilot.md) | Server OBSERVE, dedicated operator signature and approved read window. Mock reads never establish connectivity. Field trial BLOCKED_EXTERNAL |
| REPLAY | Recorded T81 SUMO trajectories and an independent synthetic ROI | Read-only, local assets |
| SIMULATION | Signed dispatch actions and synthetic GPS | Single worker, SAFETY_MODE=SIMULATION and SIMULATION_ONLY=true |
| T80 shadow job | One bounded paired simulation, observed and simulated fields separated | Simulation capability and SUMO tools, no public output |
| T94 gate and drain | Local SUMO program review and [paired decision logs](task-reports/T94.md) | Offline CLI, read-only Experiments view, no vehicle commands or public outputs |
| ESP32 bench | Optional isolated LED model | Physical acceptance pending, absent from the replay |
| HCMC field sources | Registry candidates only | BLOCKED_EXTERNAL pending reviewed grants and calibration |
| Public infrastructure | Unsupported | No deployment or field override in scope |

The [application](../../apps/api/src/main.py) registers V2 routers alongside V1. The disabled-by-default flags in [settings](../../apps/api/src/config.py) are not a general access-control boundary. Use loopback, one worker and synthetic coordinates. Some advisory reads are unsigned. The demo key, nonce cache and in-memory audit support this local exercise only. Docker and GitHub Pages configurations describe build options. Their presence does not establish a running production service.

## From demand to an isolated intervention

```text
T72 signed plan event -> T73 directed receiving space
                           |                |
                           v                v
                     T74 A turn grant   T75 B discharge window
                           +-------+--------+
                                   v
                         Safety Gateway review
                                   v
                       SUMO -> signal log audit
```

- Storage is per receiving lane, vehicle class and admissible turn. Missing coverage or a blocked exit withholds service. The [storage model](../../controller/scheduler/link_storage.py) tests the actual requested batch.
- T74 permits a single 6 s delay for the approved turn at A. The straight escape remains open. The feeder queue plus arrivals must be below half of storage, service must fit the remaining 14 s and oldest predicted wait through service must stay within 60 s. The planner also requires a verified drain, access, egress, pedestrian clearance and no competing priority. [Gate evidence](task-reports/T74.md)
- T75 considers protected 6 s discharge increments at B. It checks the upper admission bound against available space, the side queue, pedestrian and priority status and fresh evidence. It scores a 60 s horizon under early and late arrivals. On timeout it discards the partial ranking and uses a still-valid bounded grant or nominal service. T83 adapts these checks to one intervention opportunity. [Optimizer and limits](task-reports/T75.md)
- The [Signal Safety Gateway](../../controller/safety/signal_safety_gateway.py) reviews protected movements, conflict matrices, green limits, yellow and all-red intervals. The simulator's expiring heartbeat falls back through the local phase sequence. T78 records the current INV-01 through INV-06 checks. [Gateway audit](task-reports/T78.md)

## Readiness, release and recovery

T77 requires two fresh, complete observations for a simulated segment. Route continuity, queue, occupancy, pedestrian status, protected service and downstream clearance matter. The terminal stop needs verified space. A fresh camera preview alone cannot establish READY. The operator proposal expires with its evidence. Loss of evidence can return UNKNOWN or PARTIAL. A route replacement resets history. GPS passage releases traversed links. [Readiness evidence](task-reports/T77.md)

Stop the local services with Ctrl+C. Remove temporary operator credentials from the process environment when done. Reopening the offline player needs no server state. If a release check fails, retain the evidence and use the previous reviewed package until the affected workflow passes again.
