# Data and model cards

## Four-class traffic detection

The [T89 dataset](../../data/pilots/yolo_v2/DATASET_CARD.md) has no eligible frames in train, validation or test. The [YOLO11s card](../../models/T89-model-card.md) documents a CPU check on one known package image. Held-out metrics and motorcycle occlusion errors remain unavailable. [Audit and export evidence](task-reports/T89.md)

## Source registry and rights

The [registry](../../data/cameras/registry.json) lists two HCMC candidates and one project-owned replay. CAM_ITS_HCMC_0104 and CAM_ITS_HCMC_0522 have unresolved identity, orientation, permission and coverage. Treat both as BLOCKED_EXTERNAL. A public metadata page supplies neither an ingestion grant nor a retention license. The [source audit](source_audit.md) records the evidence and review process.

The packaged configuration leaves ingestion disabled. The [catalog](../../apps/api/src/routers/cameras.py) reads a separate grant file only with V2_CAMERA_INGESTION_ENABLED and CAMERA_GRANTS_FILE configured. A reviewer must establish permitted use, origin, cadence, expiry, preview and retention scope before any field work. Keep credentials and grant material outside Git. A preview grant does not establish training rights. CI uses local replay and mocked HTTP. [Ingestion tests](task-reports/T66.md)

## Data card · clearway-road-replay

ClearWayAI contributors generated 12 synthetic 64 × 32 frames at 6 FPS. The [calibration](../../data/calibration/v2/clearway-road-replay.json) defines the upper-lane ROI v1 and masks. Only frames 6, 8 and 10 have [manual labels](../../data/cameras/congestion_holdout.json), reviewed 11 December 2026. Each contains one vehicle and a FREE label. T84 uses those manual labels. The clip has no surveyed metric area, independent field sessions or labeled night, rain and motorcycle slices. The [pilot protocol](task-reports/T70.md) documents missing field data.

| Field | Interpretation |
| --- | --- |
| count | Detections within the eligible ROI for the sampled frame. Zero can be a detector miss. |
| occupancy_proxy | Fraction of usable road pixels covered by the union of vehicle regions, excluding static masks. |
| density_veh_per_100m2 | 100 × count divided by surveyed usable area in square metres. Unavailable on the replay. |
| flow_vph | Tracked crossings of the virtual line in a continuous ten-second window of calibrated video, scaled to vehicles per hour. |
| speed_kmh and queue_length_m | Require applicable calibration and temporal evidence. A single image cannot establish tracked motion. |
| FREE, MODERATE, HEAVY, CRITICAL | ROI-specific load bands with smoothing and hysteresis. UNKNOWN indicates insufficient evidence. |

Retain source ID, mode, ROI revision and capture or media clock. Stale, duplicate and occluded frames are quality signals. Do not substitute receipt time for missing capture time. A null value means unavailable. Check [perception](task-reports/T68.md) and [metric evaluation](task-reports/T69.md) before interpreting counts.

The [T90 comparison](../../models/T90-model-card.md) separates reviewed replay frames from scripted load patterns. The dashboard uses the distance to the switching boundary to show when small changes in occupancy could change the label. All three labeled replay frames returned UNKNOWN.

## Model card · camera perception

The [weight manifest](../../models/weights_manifest.json) describes model provenance. T68 exercised COCO-pretrained YOLO11s on CPU and controlled tracking sequences. T69 missed all three labeled synthetic vehicles and abstained on all three states. The manually reviewed FREE labels do not demonstrate detector accuracy. Installing a runtime alone cannot establish checkpoint identity or licensing. When the model is absent, preserve unavailable metrics.

## Inbound ETA

The [T93 replay](task-reports/T93.md) fits ridge regression on T71 SUMO seeds 101–124 and measures seconds from green onset until a probe leaves one inbound edge. On seeds 125–140, MAE was 0.274 s and RMSE was 0.331 s. The free-flow baseline had MAE 4.080 s. These errors apply only to this simulated approach. The dynamic route uses separate engineering margins. No field evaluation is available.

## Model card · dispatch clearance

[T92](task-reports/T92.md) calibrated the T91 discharge formula separately for each gate and drain combination on a new set of seeds. Of 80 evaluation episodes, 54 received an interval and 26 were declined. At a 90% target the interval covered 53 of the 54 issued forecasts with a mean width of 3.80 seconds. [Coverage and error by load and motorcycle share](../../models/clearance/plan_v2/uncertainty/evaluation.json). These observations share one simulated movement. The coverage figure does not apply to field traffic, ETA or the joint probability of meeting a deadline.

[T91](task-reports/T91.md) evaluates a separate decision-to-threshold endpoint on three successive gate and drain pairs in the T79 network. The [offline models](../../models/clearance/plan_v2/MODEL_CARD.md) use five pre-decision samples. Four episodes did not reach the threshold within 32 seconds. Reported errors are conditional on observed clearance. Field validation remains unavailable.

The [frozen registry](../../models/clearance/model_registry_manifest.json) and [residual calibration](../../models/clearance/dispatch_residuals.json) cover the eastbound through movement at SUMO node_a under NODE_A_EB_THROUGH_90S. The label measures green onset to the last queued vehicle's rear clearing the junction. The [40 simulated episodes](../../simulation/experiments/dispatch_clearance_episodes.json) use seeds 101–124 for calibration and 125–140 for evaluation. Existing weights were reused. These results cover this program and demand distribution.

| Estimate | Required history | Held-out MAE | Upper bound coverage |
| --- | --- | --- | --- |
| Gradient boosting | One complete observation | 3.46 s | 15/16 |
| GRU | Five complete samples at 1 Hz | 11.74 s | 15/16 |
| Queue fallback | In-range measured queue | 0.96 s | 16/16 |

The [forecast](task-reports/T71.md) checks movement mapping, feature domain, model hashes and evidence age. An unsupported program or unknown queue leaves the deadline unavailable. Keep the ETA window, clearance upper bound, transition and buffer distinct. A forecast is advisory.

## Benchmark card · paired simulation

The [T83 results](task-reports/T83.md) cover 270 scenario, seed and policy combinations. Thirty downstream-blocked trials needed full six-policy extensions from 420 to 840 s. Both logs remain available. Overall 95% intervals use five seed means of paired differences. B4 had a larger peak side queue than B3. B5 showed no clear improvement over B0. These measurements do not predict field performance.
