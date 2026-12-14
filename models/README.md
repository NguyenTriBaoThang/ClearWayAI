# ClearWayAI Model Registry (`models`)

## V2 scope

The [T104 evaluation](rl/t104/evaluation.json) records the checkpoint hashes, paired costs and applied prefixes. The three JSON checkpoints in `rl/t104` include actor, critic, Adam state, random generator state and update logs. They are limited to the [isolated SUMO experiment](../docs/v2/task-reports/T104.md). No dispatch or field adapter loads them.

[T93 ridge coefficients and test predictions](clearance/plan_v2/eta_regression.json) use metres, km/h, queue count and motorcycle fraction at green onset. The target is seconds until an inbound probe exits one simulated approach. This offline evaluation has no field calibration. [Scope and reproduction](../docs/v2/task-reports/T93.md)

[T92](../docs/v2/task-reports/T92.md) adds plan-specific conformal margins to the T91 discharge formula. The [calibration file](clearance/plan_v2/uncertainty/calibration.json) pins the registry, coefficients and ordered schema. Each coverage level is a marginal target for similar simulations. The service abstains on unsupported inputs.

[T91 plan models](clearance/plan_v2/MODEL_CARD.md) use simulated time from a gate and drain decision to the storage and queue thresholds. Use the dedicated [registry](clearance/plan_v2/registry.json) for offline experiments. These checkpoints are incompatible with the T71 dispatch target.

The [T90 comparison](T90-model-card.md) keeps the reviewed threshold policy active. The learned candidates only ran in a separate scripted experiment.

Use [T89](T89-model-card.md) for YOLO11s training and export. Only the COCO-pretrained camera checkpoint has been verified. The older seven-class figures in [weights_manifest.json](weights_manifest.json) lack matching training evidence. The T89 CLI stops if the checkpoint is missing.

The [V2 model cards](../docs/v2/validation.md) describe the calibration cohorts, detector misses and abstentions. Use the [clearance registry](clearance/model_registry_manifest.json) and [residual margins](clearance/dispatch_residuals.json) together. The V2 predictor returns an unavailable deadline when the movement or queue evidence is missing.

Manages trained model weights, evaluation cards, weights manifests, and inference metadata.

---

## 1. Directory Structure

```
models/
├── weights_manifest.json   # Cryptographic manifest of official weights & benchmarks
├── detection/              # YOLOv8s / YOLO11 best.pt & ONNX exports (Git LFS)
├── tracking/               # ByteTrack tracker configurations
├── clearance/              # Trained XGBoost joblib pipelines & LSTM PyTorch checkpoints
└── README.md
```

---

## 2. Detection evidence

The previously described seven-class detector targets have no verified field benchmark in this proposal. The [T68 report](../docs/v2/task-reports/T68.md) describes the registered pretrained checkpoint and controlled tests. Missing camera inference must remain unavailable in V2.

## 3. Clearance Prediction Models (Tasks 34 & 35 VERIFIED)

### 3.1 Tabular Baseline Models (Task 34)
Trained on 600 empirical episodes with strict node-based zero-leakage validation (Train: Nodes A & B, Val: Node C, Test: Node D):

| Model | Test MAE | Test RMSE | Test $R^2$ | Inference Latency | Status |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Linear Regression (Ridge)** | 2.420 s | 3.722 s | 0.9480 | 0.105 ms | Baseline |
| **Random Forest** | 1.415 s | 2.344 s | 0.9794 | 14.580 ms | Non-linear ensemble |
| **Gradient Boosting** ★ | **1.202 s** | **1.997 s** | **0.9850** | **0.542 ms** | **Production Tabular Winner** |

### 3.2 Sequential Neural Models (Task 35)
Trained on 720 sliding window sequences ($K=5$ history steps) from 120 rollouts across disjoint nodes:

| Model | Type | Val MAE | Test MAE | Test RMSE | Test $R^2$ | Inference Latency | Status |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **ClearanceGRU** ★ | Sequence GRU | 5.168 s | 4.733 s | 8.755 s | 0.8280 | 0.778 ms | **Best Sequence Model** |
| **ClearanceLSTM** | Sequence LSTM | 6.556 s | 5.276 s | 10.054 s | 0.7732 | 0.679 ms | Real-Time Sequence |
| *Gradient Boosting (Ref)* | Tabular Baseline | 1.062 s | 1.202 s | 1.997 s | 0.9850 | 0.542 ms | Pure Static Baseline |

### 3.3 Clearance Model Registry & Multi-Tier Fallbacks (Task 36 VERIFIED)
Managed via `ai/clearance/model_registry.py` with catalog stored at `models/clearance/model_registry_manifest.json`:

- **Dynamic Champion Routing:**
  - Sequence buffer $\ge 5$ observations $\to$ **`clearance_gru`** (Sequential Champion).
  - Single instantaneous snapshot $\to$ **`gradient_boosting`** (Tabular Champion).
- **Multi-Tier Fail-Safe Hierarchy:**
  - **Tier 0 (AI Inference):** Normal AI execution with input domain verification and output anomaly audit.
  - **Tier 1 (Kinematic Physical Fallback):** LWR shockwave discharge physics formula (`QueueDischargeSimulator`) triggered on low confidence ($< 0.60$), domain violation, or AI exception.
  - **Tier 2 (Conservative Default Fallback):** Safe fail-safe static constant ($25.0\text{ s}$) triggered on missing/corrupted inputs.

---

## 4. Registry Policies

- **Cryptographic Hashing:** All artifacts must have SHA-256 checksums documented in `weights_manifest.json`.
- **Git LFS Management:** Weights are excluded from standard Git commits and managed via Git LFS or external bucket storage.
- **Graceful Fallback:** The inference engine (`YOLOInferenceEngine`) provides deterministic mock detection if `.pt` files are absent during CI/CD.
