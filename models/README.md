# ClearWayAI Model Registry (`models`)

Kiểm tra mã SHA-256 trước khi nạp. Tách trọng số pretrained, mô hình dự báo và checkpoint nghiên cứu. [Hướng dẫn V2](../docs/v2/reproduction.md)

Kiểm tra từ gốc dự án trong môi trường phát triển đã cài phụ thuộc.

```bash
python -m pytest -o addopts= -q --import-mode=importlib tests/test_clearance_model_registry.py
```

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

## 3. Clearance prediction

See [T71 evaluation](../docs/v2/task-reports/T71.md) and [T91 plan-conditioned model card](clearance/plan_v2/MODEL_CARD.md). Compare models only on the same held-out split.

## 4. Registry Policies

- **Cryptographic Hashing:** All artifacts must have SHA-256 checksums documented in `weights_manifest.json`.
- **Git LFS Management:** Weights are excluded from standard Git commits and managed via Git LFS or external bucket storage.
- **Graceful Fallback:** The inference engine (`YOLOInferenceEngine`) provides deterministic mock detection if `.pt` files are absent during CI/CD.
