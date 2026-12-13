## Description
<!-- Provide a concise description of what this PR introduces, fixes, or enhances. -->

For V2 changes, link the [task evidence](../docs/v2/COMPLETION_MATRIX.md) and list any missing field permissions or skipped tests. For release proposals, review the [release checklist](../docs/v2/release.md) and manifest diff.

**Related Task(s):** Txx (refer to [TASK_BOARD.md](../docs/TASK_BOARD.md))  
**Type of Change:**
- [ ] `feat`: New feature or capability
- [ ] `fix`: Bug fix
- [ ] `3d`: Three.js / WebGL scene adjustment
- [ ] `sim`: SUMO network, scenario, or TraCI adapter change
- [ ] `ai`: Computer vision or clearance prediction model update
- [ ] `safety`: Controller constraints, safety gateway, or fail-safe logic
- [ ] `docs`: Documentation, README, or experiment notes
- [ ] `chore`: Maintenance, dependencies, or CI/CD

---

## Safety & Operational Boundary Verification
> [!IMPORTANT]
> Verify the simulation and safety boundaries below.
- [ ] **SIMULATION_ONLY:** All traffic signal adjustments are confined to SUMO simulation or isolated physical test bench.
- [ ] **No Public Overrides:** No commands bypass yellow/all-red transition rules or green-conflict matrices.
- [ ] **Data Provenance Labeled:** All telemetry is explicitly tagged (`DEMO_FIXTURE`, `SUMO_SIMULATED`, `OFFLINE_VIDEO`, `SHADOW_ADVISORY`, or `LIVE_CONNECTED`). No mock data is claimed as real field telemetry.
- [ ] **Privacy & Security:** No raw sensitive camera footage, unblurred faces/license plates, or credentials committed.

---

## Quality Checklist
- [ ] Run `python -X utf8 scripts/check_all.py` and `npm --prefix apps/web test`. Record any skipped integrations.
- [ ] Build shared code and the web app with `pnpm build`. Build the portal with `npm --prefix docs-site run build` and run `node docs-site/tests/check-build.mjs`.
- [ ] **3D Rendering Quality:** WebGL scene maintains >= 30 FPS with no clipping or floating meshes.
- [ ] Update the V2 matrix, task report and affected READMEs. Verify the proposal with `python -X utf8 scripts/package_release.py --verify-only`.
- [ ] **Visual Proof / Screenshots:** Attached below for any UI, 3D viewport, or simulation output changes.

---

## Visual Evidence / Screenshots / Simulation Logs
<!-- Attach screenshots, gif/mp4 screen recordings, or terminal test logs here -->

```bash
# Paste verification test output or reproduction command here
```

