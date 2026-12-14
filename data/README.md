# ClearWayAI Data Subsystem (`data`)

Ghi nguồn, quyền, thời điểm và phiên bản cho từng tập. Thiếu quan sát được giữ nguyên, không điền số 0. [Hướng dẫn V2](../docs/v2/validation.md)

Kiểm tra từ gốc dự án trong môi trường phát triển đã cài phụ thuộc.

```bash
python -m pytest -o addopts= -q --import-mode=importlib tests/test_data_governance_and_video.py
```

## V2 scope

The [T91 SUMO dataset](../simulation/experiments/plan_clearance_episodes.json) groups four plans per seed and records right-censored observations with a null clearance time. [Schema and split](../models/clearance/plan_v2/MODEL_CARD.md)

[T90](../models/T90-model-card.md) reuses the [reviewed sessions](pilots/hcmc_v2/manifest.json) and [annotation rubric](pilots/hcmc_v2/ANNOTATION_GUIDE.md). The separate [scripted layouts](pilots/congestion_v2/layouts.json) exercise the classifiers under controlled detection loss. Keep them out of field splits.

The [T89 dataset card](pilots/yolo_v2/DATASET_CARD.md) defines reviewed bounding boxes, camera and session isolation, and the private field grant ledger. The versioned split is empty pending permission and annotation.

The [T88 registry report](../docs/v2/camera-source-report.md) records the blocked candidates and a [sanitized local replay sample](../docs/v2/task-reports/T88-sample.json). Neither candidate has confirmed coverage on the T79 corridor.

See the [T86 source inventory and read-only protocol](../docs/v2/field-pilot.md) for data minimization, review responsibilities and stop conditions. The proposal grants no access.

[Camera registry](cameras/registry.json) · [Rights review](../docs/v2/source_audit.md) · [Sample definitions](../docs/v2/validation.md). The two HCMC sources are BLOCKED_EXTERNAL. Only the project-owned clip is available for the packaged replay. Keep grants, private media and credentials out of version control.

Houses synthetic seed fixtures, dataset manifests, privacy scrubber pipelines, YOLO annotation datasets, and data governance checks for project fixtures.

---

## 1. Directory Structure

```
data/
├── calibration/            # 4-point Planar Homography calibration profiles
│   ├── cam_hcmc_d1.json         # HCMC D1 (14m x 80m approach ground plane)
│   ├── cam_hcmc_d5.json         # HCMC D5 (16m x 75m approach ground plane)
│   ├── cam_hanoi_hk.json        # Hanoi Hoan Kiem (12m x 70m approach ground plane)
│   └── cam_synth_corridor.json  # Digital Twin corridor approach profile
├── manifests/              # Immutable JSON metadata manifests with SHA-256 digests
│   ├── manifest_hcmc_d1_peak.json       # HCMC D1 morning peak (76.5% motorcycles)
│   ├── manifest_hcmc_d5_rain.json       # HCMC D5 evening rain & wet reflections
│   ├── manifest_hanoi_night.json        # Hanoi Hoan Kiem nighttime lighting
│   └── manifest_synthetic_corridor.json # Digital twin SUMO corridor ground truth
├── splits/                 # Zero temporal/spatial leakage dataset splits
│   └── splits.json         # Disjoint scene & camera partition metadata
├── processed/
│   └── yolo/               # YOLOv8 / YOLOv11 dataset format (7 vehicle classes)
│       ├── dataset.yaml    # Dataset paths, nc=7, class names
│       ├── images/         # [train, val, test]
│       └── labels/         # [train, val, test] normalized bounding boxes
├── scripts/                # Anonymization, validation & audit utilities
│   ├── anonymize.py             # Decree 13 face & license plate privacy scrubber
│   ├── validate_manifests.py    # Strict Pydantic JSON manifest validator
│   ├── split_dataset.py         # Scene-based zero-leakage dataset partitioner
│   └── check_dataset_leakage.py # Mathematical leakage & label integrity auditor
├── seed/                   # Seed fixtures labeled DEMO_FIXTURE for offline UI testing
│   └── traffic_fixture.json
└── raw/                    # Raw ingress quarantine (retention <= 14 days)
```

---

## Kiểm tra dữ liệu

Các manifest mẫu mô tả cấu trúc. Quyền sử dụng phải được xác minh riêng. Xem [thẻ tập ảnh](pilots/yolo_v2/DATASET_CARD.md) và [quy trình quan sát](../docs/v2/shadow-pilot.md). Kiểm tra bản ghi trùng và phân tách nguồn trước khi đánh giá. Không lưu khuôn mặt, biển số hoặc khóa truy cập trong hồ sơ chia sẻ.
