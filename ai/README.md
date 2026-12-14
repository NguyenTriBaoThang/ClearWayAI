# ClearWayAI Intelligence & Machine Learning Subsystem (`ai`)

## V2 scope

T104 uses [Gymnasium](rl/sumo_env.py) and the NumPy PPO agent. Install the repository requirements, then run `python -m ai.rl.train_sumo --output .clearway/ppo` to train on the reviewed SUMO branches. Each minibatch uses the original allowed actions. See [results and checkpoint recovery](../docs/v2/task-reports/T104.md).

Run `python -m ai.clearance.traffic_eta` from the repository root to refit the [T93 SUMO probe model](../docs/v2/task-reports/T93.md) on T71 seeds 101–124 and reproduce the held-out evaluation and route comparison.

Run `python -m ai.clearance.calibrate_plan` to rebuild the [T92 calibration](../models/clearance/plan_v2/uncertainty/calibration.json) and [evaluation](../models/clearance/plan_v2/uncertainty/evaluation.json) from frozen SUMO data. [Prediction checks](clearance/uncertainty.py) enforce the model and feature hashes, time grid, supported movement, training ranges and per-plan censoring rule.

With the `clearance` extra installed, `python -m ai.clearance.plan_models` fits a discharge formula, XGBoost and the existing NumPy GRU from the frozen T91 scenarios. The [offline registry](../models/clearance/plan_v2/registry.json) is separate from T71. See the [feature contract and evaluation](../models/clearance/plan_v2/MODEL_CARD.md).

The [T89 CLI](detection/traffic_yolo.py) audits the [four-class dataset](detection/traffic_dataset.py) before training, evaluation or export. See [metrics](detection/traffic_metrics.py) and [commands](../models/T89-model-card.md). The legacy `train_yolo` command only prepares a plan.

T87 uses [single-row encoding](clearance/features.py) for tabular inference. The [parity test](../tests/test_clearance_tabular_models.py) compares the feature matrix with batch preprocessing, including an unseen category. The fitted statistics and model files are unchanged.

The [T86 research design](../docs/v2/research-plan.md) proposes calibrated ETA and clearance intervals, graph forecasting and constrained planning. The proposal adds no trained model.

[Data and model cards](../docs/v2/validation.md) separate synthetic labels from detector output. YOLO11s missed the three labeled T69 frames. For dispatch bounds, check [T71](../docs/v2/task-reports/T71.md) before choosing a movement or model.

## Camera density and congestion (T69, T90)

The [comparison CLI](state/congestion_comparison.py) runs the registered detector on reviewed sessions and benchmarks the classifiers separately on scripted scenarios. See the [T90 model card](../models/T90-model-card.md) for selection, missing classes and limitations.

In **Dashboard → Camera sources & frame preview**, select a camera to see the reason for its congestion state. The observation API returns the same result in `congestion`, alongside the camera ID, timestamps, mode, directed edge and ROI version. Replay uses its media clock. A field estimate requires a fresh capture timestamp. The legacy V1 approach estimator continues to serve its existing callers.

| Field | Interpretation |
|---|---|
| `count`, `occupancy_proxy` | Detected vehicles in the ROI and the fraction of usable road pixels covered by the union of their boxes. |
| `density_veh_per_100m2` | Count per 100 m² of visible road. The checked homography projects the same mask used for occupancy, including all static exclusions. |
| `speed_kmh`, `queue_length_m` | T68 measurements from calibrated tracks with sufficient visibility and history. |
| `flow_vph` | Distinct tracked vehicles crossing the finite stop line in either direction in a full ten-second window of continuously tracked, calibrated video, scaled to vehicles/hour. |
| `switch_margin`, `uncertainty` | Distance from smoothed occupancy to the closest switching boundary. NEAR_SWITCH means the distance is at most the ROI hysteresis width. UNKNOWN has no margin. |
| `confidence`, `freshness` | Mean vehicle detection confidence and the sample's time basis. The confidence is a detection score. |

For each reviewed camera/ROI, the optional `congestion` block specifies the detector, three increasing occupancy thresholds, hysteresis margin, minimum confidence and review reference. Choose thresholds from local load scenarios and record their basis. The replay's thresholds use the size of a painted vehicle on the upper lane. Smoothing uses a two-second half-life. After initialization, a band change requires crossing the threshold plus or minus its margin. History resets on quality failure, changed ROI, reversed time or gaps over ten seconds. Missing thresholds, an unverified empty detection or low confidence give `UNKNOWN`. Missing physical measurements serialize as null. [Replay profile](../data/calibration/v2/clearway-road-replay.json)

Run `python -m ai.state.evaluate_camera_congestion` in the model-enabled environment to score the frozen, visually labeled replay frames. The output includes count MAE, state coverage, count coverage, macro F1 across supported reference states, the confusion matrix including abstentions and the motorcycle/night/rain slices. [Evaluation and limits](../docs/v2/task-reports/T69.md)

## Camera vehicle observations (T68)

The camera API uses the COCO-pretrained YOLO11s checkpoint. In the Python environment that runs the API, install `python -m pip install "ultralytics>=8.3,<9"`. Download the file identified by `camera_detectors.yolo11s-coco.source` to `models/yolo11s.pt`. The worker checks the byte length and SHA-256 before loading it. Missing weights, a mismatched digest or an unavailable runtime produce an unknown observation. [Weights manifest](../models/weights_manifest.json)

Open **Dashboard → Camera sources & frame preview** and choose the offline replay. **Show vehicle detections** toggles labels, boxes and available tracks independently of the ROI. The HTTP entry point is `GET /api/v2/cameras/{source_id}/observation`. Set `include_preview=true` to request the permitted preview and boxes. A field source with display permission uses the privacy-blurred preview. [TrafficObservation schema](../packages/shared/schemas/TrafficObservation.json)

[Camera-local projection](localization/observation_layer.py) maps normalized bottom-center contacts through the reviewed homography. Samples must be continuous within 200 ms and visible in the ROI. A cut, mask or clock reversal breaks the trail. Rebuild the isolated T67 grid example with `python -m simulation.experiments.export_observation_grid`. It evaluates the bundled synthetic clip with a bright-block detector, leaves the production profile unchanged and provides no field calibration. [T101 error report](../docs/v2/task-reports/T101.md)

Counts include motorcycles, cars, buses and trucks whose bottom-center point falls within the reviewed road and outside static masks. Occupancy is the fraction of usable road pixels covered by the union of vehicle boxes. Overlap counts once. A usable image with no detections returns four zero counts, zero occupancy and null mean confidence. A stale, invalid or unusable frame has null traffic metrics. Dark, flat and saturated images trigger visibility checks. Authorized sources may also report `RAIN`, `DARK` or `OCCLUDED` in the comma-separated `X-Scene-Conditions` header on a snapshot or MJPEG part. Rain and partial occlusion rely on those source flags.

Snapshots provide image measurements only. For video, ByteTrack uses capture timestamps. For replay it uses positions on the six-FPS media clock. A gap over 0.2 seconds, a repeated or reversed timestamp, or a replay wrap starts a new sequence. Speed and queue length require a checked metric calibration and measured track history spanning at least 0.3 seconds for every detected vehicle. The queue estimate is the farthest upstream distance to the stop line among tracked vehicles moving at most 3 km/h. The API adds stop-line flow when T69 has a complete window. Wait time remains null. Inspect `temporal_status`, `quality_flags` and `metric_availability` before consuming measurements. [T68 evidence](../docs/v2/task-reports/T68.md)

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
5. **Camera localization (T60)** uses homography and Kalman filtering on the project test geometry. Field camera calibration and accuracy are unverified.

---

## 3. Data & Weights Governance

- Large binary weights (`*.pt`, `*.onnx`) are tracked via Git LFS and stored in external artifact registries.
- Models must maintain a verifiable SHA256 checksum and evaluation card (`MODEL_CARD_TEMPLATE.md`).
- Unverified models remain flagged as `EXPERIMENTAL` and cannot actuate simulation phases.

