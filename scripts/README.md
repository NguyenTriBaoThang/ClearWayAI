# ClearWayAI Automation & Developer Scripts (`scripts`)

Chạy kiểm tra liên kết và xác minh gói từ gốc. ZIP demo chỉ gồm trình phát và tệp hỗ trợ, khác gói hồ sơ duyệt. [Hướng dẫn V2](../docs/v2/local-deployment.md)

[Kiểm tra T110](../docs/v2/task-reports/T110/reproduce.md) · Chạy `python -m scripts.final_acceptance` để đối chiếu hồ sơ đã ghi với mã và báo cáo. Thêm `--strict` để trả mã lỗi khi chưa đủ điều kiện phát hành ngoại tuyến. Kết quả kiểm tra tính toàn vẹn của hồ sơ không cấp quyền vận hành thực địa.

Kiểm tra từ gốc dự án trong môi trường phát triển đã cài phụ thuộc.

```bash
python -m pytest -o addopts= -q --import-mode=importlib tests/test_local_stack_v2.py
```

## V2 scope

For a fresh installation, run `python -m scripts.local_stack install` using CPython 3.13. Use the new environment to run `python -m scripts.smoke_local_stack`. The [T108 guide](../docs/v2/local-deployment.md) explains the profile switches, model verification, database maintenance and `--offline-demo` archive.

Run `node apps/web/tests/record-integrated-demo.mjs` to capture the full offline session, then `python scripts/finish_demo_video.py --ffmpeg <executable>` to encode and validate the [five-minute presentation](../docs/v2/task-reports/T107.md).

Run `python scripts/system_qa.py --secrets` to check Git worktree text files without printing matching values. Follow [T106](../docs/v2/task-reports/T106.md) to collect test XML, browser screenshots and package audits. Run `python scripts/system_qa.py` to combine these into `.clearway/t106/results.json`. Review the failed checks before release.

Run `python -m scripts.camera_source_report` to print [T88 offline metadata](../docs/v2/camera-source-report.md). An optional `--output` path saves JSON. This script never loads deployment grants or exports images.

Run `python scripts/check_progress.py` to check the [86-task review](../docs/v2/completion-matrix.md) against recorded results. Add `--junit path/to/results.xml` to use fresh pytest evidence. Missing evidence and failing tests return exit code 1. Add `--strict` to fail on outstanding review gaps as well. The command never changes task status.

Use [the release checklist](../docs/v2/release.md) for builds and required gates. `python -m scripts.dispatch_request` signs local requests as shown in the [API guide](../docs/v2/api.md).

> **Monorepo Quality Gates, Link Verification, Visual Fidelity Audit, and Bootstrap Scripts**

[![Scripts: Python 3](https://img.shields.io/badge/Scripts-Python%203%20%7C%20PowerShell%20%7C%20Bash-blue.svg)](check_all.py)

---

## 1. Directory Structure

```
scripts/
├── check_all.py                     # Primary Monorepo 5-Gate Quality Checker (Task 52)
├── verify_markdown_links.py         # Zero-broken internal relative link validator (Task 57)
├── package_release.py               # Release packaging & SHA-256 manifest generator (Task 58)
├── audit_visual_fidelity_and_fps.py # Visual fidelity, WebGL canvas, and 60 FPS auditor (Task 51)
├── prepare_demo.py                  # Preloader for verified scenarios and demonstration fixtures
├── bootstrap.ps1                    # Windows PowerShell automated setup and dependency installer
├── bootstrap.sh                     # Linux/macOS Bash automated setup and dependency installer
└── README.md
```

---

## 2. Utility Scripts Documentation

### 2.1 Monorepo Quality Checker (`check_all.py`)
Runs internal link verification, system specifications and schemas, Ruff lint, API mypy and both Python test directories. Run the web and docs builds separately.

```bash
python scripts/check_all.py
```

---

### 2.2 Markdown Link Validator (`verify_markdown_links.py`)
Scans all 55+ repository markdown files, extracts internal relative markdown links (`[text](path/to/target.md)`), resolves them against the filesystem, and flags any broken references.

```bash
python scripts/verify_markdown_links.py
```

---

### 2.3 Release Packaging & Integrity Manifest (`package_release.py`)
Validates that all core deliverables and documentation artifacts exist, calculates their SHA-256 cryptographic hashes, and generates `release_manifest.json` for a local v0.2.0 review bundle. The --verify-only option checks the existing hashes. The optional archive is a selection of review materials and the portable demo.

```bash
python scripts/package_release.py
python scripts/package_release.py --create-archive
```

---

[Operator and deployment tools](../docs/v2/local-deployment.md) · [Review procedure](../docs/v2/release.md)
