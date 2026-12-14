# Start ClearWay V2 locally

For a new installation, use the [T108 local deployment guide](local-deployment.md). It provides the locked CPU environment, three isolated API profiles, backup and restore commands, and the small offline package. The developer setup below uses the broader training and test environment.

The v0.2.0 proposal covers isolated simulation, a synthetic camera and recorded comparisons. The HCMC field feed is BLOCKED_EXTERNAL. Start with the recorded demo to see the entire mission without installing a model or running the API.

## Five-minute walkthrough

Open apps/web/public/demo/index.html from disk with all six demo files in the same folder. See [T107](T107-operator.md) for the integrated run. Alternatively, run the following command from the repository root with Node installed.

```bash
npm run demo
```

Open [the loopback player](http://127.0.0.1:4174/), select Phát and pause at 02:15. Both panels show SUMO time 54.5 s. B2 has a yellow arterial signal at B. V2 uses B4 with a green extension. The independent camera preview has a separate frame clock. The [operator guide](T107-operator.md) gives the timeline and a checklist.

## Interactive console

Install Python dependencies and the JavaScript workspace from the repository root. Use an activated Python environment, Node 22.6+ or 24 and pnpm 9. Keep one API process for the demonstration.

```powershell
python -m pip install -r requirements.txt
pnpm install --frozen-lockfile
$env:SAFETY_MODE = "SIMULATION"
$env:SIMULATION_ONLY = "true"
$env:V2_CAMERA_INGESTION_ENABLED = "false"
$env:CLEARWAY_DEMO_OPERATOR_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Demo operator key" -AsSecureString)).Password
npm run dev:all
```

Use a local demo key of at least 32 bytes. Leave it out of source control, shell history and VITE variables. OBSERVE and REPLAY work without this key. Check [health](http://127.0.0.1:8000/health), then open [Dispatch](http://127.0.0.1:3000/dispatch).

1. Select SIMULATION. Choose Ben Thanh Hub, Ly Thuong Kiet Scene and Cho Ray Hospital Gate on the map. Select AMB-115 and enter the same key in Demo operator key.
2. Select Dispatch mission. Save the ID and wait for the first WebSocket snapshot. Start the simulated leg, simulate scene arrival and confirm pickup. Verify the second route version before starting that leg.
3. Simulate hospital arrival and close after recovery. For a scene-only exercise, omit the hospital and recover after the scene stop. These actions advance synthetic GPS events manually.

[Browser evidence and cancellation drill](task-reports/T82.md) · [API and state transitions](api.md) · [Deployment boundaries](safety.md)

## Troubleshooting

| Symptom | Check |
| --- | --- |
| The demo opens without its recording | Extract the entire ZIP before opening demo/index.html. Check recording.js, integration.js, scene.js, player.js and demo.css. |
| The API or app fails to start | Verify the active Python environment and free loopback ports 8000 and 3000. Run the command from the root. |
| Signing unavailable or HTTP 401 | Set the key before starting the API. Check the local clock and reload after a server restart to obtain the new instance ID. |
| The console says Stale or Denied | Wait for a fresh sequence. Check the key and mission ID for Denied. An API restart clears in-memory missions. |
| Camera metrics are UNKNOWN | Verify the source, frame timestamp, model availability and ROI. Use the labeled synthetic frames to inspect the UI. |
| Shadow comparison returns HTTP 503 | Check sumo and netconvert on PATH and verify the replay digest. The bundled player works without either tool. |
| The docs page is missing | Run npm --prefix docs-site run dev and open http://localhost:3001/ClearWayAI/ including the base path. |

## Reproduce results

For T83 use SUMO 1.29.0 with both executables on PATH and a fresh output directory. The full run uses nine scenarios, five seeds and six policies. Retain unfinished attempts and their whole-block extensions. Report-only reads recorded evidence and rebuilds derived files.

```bash
python -m simulation.experiments.benchmark_v2 --output simulation/output/my-t83
python -m simulation.experiments.benchmark_v2 --output simulation/output/my-t83 --report-only
```

[T105 reproduction](reproduction.md) · [Earlier T83 methodology and confidence intervals](task-reports/T83.md) · [Model and sample limitations](validation.md) · [Release checks](release.md)
