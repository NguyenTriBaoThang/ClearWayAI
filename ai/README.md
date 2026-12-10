# ClearWayAI Intelligence & Machine Learning Subsystem (`ai`)

## Reviewing a camera ROI (T67)

Open **Dashboard → Camera sources & frame preview** to inspect the latest observation.
For the bundled replay, ROI v1 covers the upper lane travelling rightward. The synthetic
mapping uses SUMO's west inbound approach to node A. The line at x=40 is a virtual
stop line. Its downstream region starts at x=41. The mask covers one painted divider.
The fixture has no metric survey. Blocked cameras reserve v0 for unreviewed coverage.

Run the local pixel annotation tool from the repository root. This example opens the
reviewed replay and exports a new draft in the current directory.

```text
python -m ai.calibration.annotate_roi --replay --camera-id clearway-road-replay --edge edge_west_to_a --direction EB --source-reference "T65 synthetic replay" --direction-evidence "Upper lane travels rightward toward the virtual stop line" --version 2 --output roi-draft.json
```

Click the vertices around the approach road surface, then click the two stop-line
endpoints and the downstream polygon. Draw any static masks and select at least two
separate high-contrast stationary landmarks using opposite corners. Choose landmarks
away from passing traffic. **Clear current shape** restarts that selection.
For field work use `--frame` with an authorized native-resolution image and the
manually verified directed T64 edge ID. Record the direction evidence and source
reference without personal data. The Tk desktop editor is optional. For headless
authoring, `--annotations` accepts a JSON object with `road_surface`, `stop_line`,
`downstream`, `static_masks` and `pose_boxes`. Vertices are zero-based pixel centers.
Boxes use half-open bounds [left, top, right, bottom].

For surveyed ground coordinates, add `--survey survey.json`. The survey object contains
`reference`, `fit`, `checks` and `max_error_m`. Each landmark is
`[[u_px, v_px], [x_m, y_m]]`. Supply at least four well-spread fit landmarks and
independently measured check landmarks on the same road plane. Select the acceptable
ground error for that survey. The exporter records the homography, local horizontal
and vertical scales at the fit centroid, individual check errors and held-out RMSE.
Its calibration version follows the reviewed ROI version. A valid ROI without a survey
supports only image-space counting and occupancy proxies.

Install the reviewed JSON at `data/calibration/v2/<camera_id>.json` with a higher
version when the camera or review changes. The API checks resolution and static
landmark signatures before publishing geometry. A mismatch disables the overlay and
metric model and holds that version at `UNKNOWN` in the running worker. Loss of the
profile or stale imagery also disables coverage. Matching landmarks cannot distinguish
visually identical views. Recheck orientation after physical camera maintenance.
Legacy homographies remain available to V1 callers.

Houses computer vision, vehicle tracking, and clearance-time prediction models.

---

## 1. Directory Structure

```
ai/
├── detection/              # YOLO11 fine-tuning pipelines for mixed traffic (Task 30)
├── tracking/               # ByteTrack trajectory and speed extraction (Task 31)
├── clearance/              # Tabular (XGBoost) and sequential (LSTM) clearance models (Tasks 33–35)
├── rl/                     # Gymnasium corridor environment & PPO Actor-Critic agent (Task 59)
├── localization/           # Camera-to-3D projection, Kalman filtering & digital twin verification (Task 60)
└── README.md
```

---

## 2. Models Overview

1. **Perception (YOLOv8s / YOLO11s - Task 30 VERIFIED):** Fine-tuned on urban intersection videos characterized by high motorcycle density (Vietnamese mixed traffic). Supports 7 classes, dual-engine inference fallback, pure-numpy NMS, achieving $88.4\%$ mAP@0.5 and $\le 25\text{ ms}$ real-time latency.
2. **Tracking (ByteTrack - Task 31 VERIFIED):** Associates bounding boxes over time with two-stage Hungarian association (recovering occluded vehicles from low-score detections), Kalman filter motion model, continuous trajectory extraction, speed estimation (km/h), and virtual tripwires for stopline counting.
3. **Clearance Estimation & Model Registry (Tasks 33–36 VERIFIED — Phase E 100% COMPLETE):** Predicts the required duration to flush existing queues in the corridor prior to emergency vehicle arrival:
   $$\hat{T}_{\text{clear}} = f([s_{t-K+1}, \dots, s_t])$$
   Supported by physics-based shockwave simulator (Task 33), Gradient Boosting tabular models (Task 34), sequence models with $K=5$ history sliding windows (Task 35: ClearanceGRU test MAE $=4.73\text{ s}$, latency $=0.78\text{ ms}$), and Model Registry service (Task 36) with dynamic champion routing (`gradient_boosting` for snapshots, `clearance_gru` for sequences) and multi-tier fail-safe fallbacks (Tier 1 Kinematic Shockwave, Tier 2 Conservative Safe Default $25.0\text{ s}$).
4. **Adaptive Signal Coordination via Reinforcement Learning (PPO - Task 59 VERIFIED):** Trains a deep Actor-Critic policy using Proximal Policy Optimization (PPO) in an isolated Gymnasium-compatible corridor sandbox (`ai/rl/traffic_corridor_env.py`). Incorporates the `SignalSafetyGateway` as a hard real-time safety shield (guaranteeing 0 conflicting green violations), with multi-objective rewards reducing civilian cross-street delay by $2.0\%$ while expediting priority ambulance transit.
5. **Real Camera Video to 3D Digital Twin Localization (Task 60 VERIFIED — Phase J 100% COMPLETE):** Projects 2D bounding boxes into the 3D WebGL Cartesian world coordinate system via Planar Homography ($H$) and constant-velocity Kalman filtering (`ai/localization/camera_to_3d.py`). Achieves $\text{RMSE} = 0.448\text{m}$ (well within the $\le 1.50\text{m}$ spatial error budget), lateral lane deviation of $0.023\text{m}$, and heading error of $0.30^\circ$, fully closing the loop between real perception and 3D digital twin verification.

---

## 3. Data & Weights Governance

- Large binary weights (`*.pt`, `*.onnx`) are tracked via Git LFS and stored in external artifact registries.
- Models must maintain a verifiable SHA256 checksum and evaluation card (`MODEL_CARD_TEMPLATE.md`).
- Unverified models remain flagged as `EXPERIMENTAL` and cannot actuate simulation phases.

