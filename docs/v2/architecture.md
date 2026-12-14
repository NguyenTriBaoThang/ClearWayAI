# ClearWay V2 architecture

The T61 design introduced additive V2 modules. Current FastAPI registration is unconditional. Configuration defaults alone do not hide routes. See the [actual routes and permissions](api.md) and [deployment matrix](safety.md).

## Data paths

```mermaid
flowchart LR
    UI[Dispatch console] -->|Signed command| API[FastAPI worker]
    API --> M[Two-leg mission]
    M --> G[GIS route lock]
    G --> P[Planner and ETA]
    R[Source registry] --> A{Permitted source}
    A -->|Yes| O[ROI and time evidence]
    A -->|No| U[Blocked or unknown]
    O --> P
    P --> H[Readiness and expiry]
    H -->|Snapshot and sequence| UI
    P --> V[Zone-local advisory]
    S[SUMO experiment] --> C[Candidate program]
    C --> SG[Safety Gateway]
    SG -->|Reviewed| T[Isolated replay and audit]
    T --> D[T84 local recording]
```

## Dispatch state machine

```mermaid
stateDiagram-v2
    [*] --> RECEIVED
    RECEIVED --> PLANNED
    PLANNED --> PREPARING
    PLANNED --> READY
    PLANNED --> PARTIAL
    PREPARING --> READY
    PREPARING --> PARTIAL
    READY --> PARTIAL
    PARTIAL --> READY
    READY --> PASSING
    PARTIAL --> PASSING
    PASSING --> READY
    PASSING --> PARTIAL
    PASSING --> ON_SCENE: scene arrival
    ON_SCENE --> PLANNED: pickup and new route
    ON_SCENE --> PREPARING
    ON_SCENE --> RECOVERY: scene only
    ON_SCENE --> CLOSED
    PASSING --> RECOVERY: hospital arrival
    RECOVERY --> CLOSED
    BLOCKED --> PLANNED
    BLOCKED --> PREPARING
    BLOCKED --> CLOSED
    CLOSED --> [*]
    CANCELLED --> [*]
```

For readability the diagram omits repeated failure edges. Every nonterminal state may transition to CANCELLED. RECEIVED through ON_SCENE can enter BLOCKED. The [domain table](../../controller/mission/dispatch_mission.py) defines allowed edges. The [console](../../apps/api/src/routers/command_center.py) imposes additional command, revision, expiry and leg checks.

## Dispatch console (T82)

The [command center](../../apps/web/src/features/dispatch/CommandCenter.tsx) at `/dispatch` starts in OBSERVE. Its camera inspector respects the existing catalog permissions and preview redaction. REPLAY opens the isolated T81 trace. SIMULATION uses [signed commands](../../apps/api/src/routers/command_center.py) and a single API worker. The [SQLite journal](../../controller/mission/journal.py) records mission progress before a successful response. Credentials and live signal grants stay outside the journal.

- `GET /api/v2/dispatch/console?mode=…` validates the selected mode and returns the demo graph, its attribution, timestamp and vehicle registry. The selector cannot change server capabilities.
- Signed `POST /api/v2/dispatch/console/missions` accepts the demo points with an idempotency key. A signed GET by ID resumes the current snapshot. Each POST to `/missions/{id}/{action}` under this prefix binds the command to the current audit revision, route ID and version under the planner lock. The client never supplies the evidence for a verified green.
- `/ws/v2/dispatch/{id}` accepts a first-frame operator signature for method `WS`, the subscription path and an empty body. The existing T78 verifier checks the boot ID, time, rate and nonce. The socket only sends data after authentication. It accepts no dispatch mutations.
- Each connection starts at sequence 1 with a version 1 snapshot. Further frames carry the full plan and mission audit history at approximately one-second intervals. A changed revision yields a mission event. Other frames refresh the plan. The client drops old revisions, hides stale metrics on disconnect or four seconds of silence and reconnects for a fresh snapshot after a gap. [Restart reconciliation](api.md#dispatch-recovery) restores the mission and original route deadlines, clears temporary evidence and rotates the server instance ID.

See [T82 verification](task-reports/T82.md) for the two-leg scenario and limitations.

## Paired simulation benchmark (T83)

The [offline runner](../../simulation/experiments/benchmark_v2.py) branches from a fixed-time SUMO trace at the first policy decision. Each policy receives only the history preceding its decision. T74 supplies the bounded feeder grant and T75 checks the discharge window. The Safety Gateway reviews all four programs before SUMO executes them. The runner checks the resulting traffic-light traces and compares vehicle histories up to the branch. T77 evaluates observed readiness on the B approach. The [T83 report](task-reports/T83.md) defines the metrics, treatments and limits of this adapter.
