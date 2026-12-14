# 🎨 ClearWayAI Brand & Media Assets Catalog

Khi dùng lại ảnh, giữ thông tin tác giả và phân biệt tài sản thương hiệu với bằng chứng chụp từ bản chạy. [Hướng dẫn V2](../docs/v2/readiness.md)

Kiểm tra từ gốc dự án trong môi trường phát triển đã cài phụ thuộc.

```bash
python -m pytest -o addopts= -q --import-mode=importlib tests/test_all_readmes_integrity.py
```

## V2 scope

[T84 screenshots](../docs/v2/task-reports/T84.md) are captures of isolated SUMO playback. Older dashboard artwork is visual reference material. For map attribution and replay rights see [T81](../docs/v2/task-reports/T81.md).

This directory hosts the official branding graphics, user interface reference benchmarks, and media assets for the **ClearWayAI** Intelligent Traffic Management & Emergency Pre-clearance Platform.

---

## 📁 Directory Structure

```
assets/
├── branding/
│   ├── clearway-banner.jpg   # Official Wide Hero Banner (1100×370 px)
│   └── clearway-logo.jpg     # Official Square Brand Icon / Logo (1024×1024 px)
├── reference/
│   └── dashboard-target.png  # UI Design Blueprint Reference Target (1254×1254 px)
└── screenshots/
    ├── welcome-portal.jpg       # Welcome Portal & Module Hub
    ├── operations-dashboard.jpg # Integrated Operations Dashboard (3D Twin + HUD)
    ├── digital-twin-3d.jpg      # Full-Screen 3D WebGL Digital Twin Viewport
    └── analytics-iot-map.jpg    # IoT Sensor Network & Operations Analytics
```

---

## 🏷️ Brand Identity & Specifications

### 1. Official Logo (`assets/branding/clearway-logo.jpg`)
- **Dimensions:** 1024 × 1024 px (Square)
- **Palette:** Cyber Blue (`#00e5ff`), Electric Cyan (`#38bdf8`), Deep Navy (`#0a1128`, `#0b132b`), Emergency Siren Red/White (`#ef4444`).
- **Elements:**
  - Dynamic "CA" highway monogram with embedded urban skyline.
  - Emergency ambulance vehicle on high-speed priority lane with glowing forward directional chevron arrows.
  - Microchip circuit traces symbolizing edge AI computation and V2X IoT coordination.
  - Distinctive "ClearWay AI" modern geometric typography.

### 2. Official Hero Banner (`assets/branding/clearway-banner.jpg`)
- **Dimensions:** 1100 × 370 px (Ultrawide)
- **Usage:** Root README header, release announcements, technical documentation cover, slide decks.
- **Visuals:**
  - Traffic Operations Center (TOC) with live video wall and operator desks.
  - Isometric cyber arterial corridor with coordinated emergency ambulance green wave.
  - Live analytics panels: Network Flow (+18%), Avg Delay (-19%), Throughput (+15%), Adaptive Signal Phase Indicators, and Digital Twin Topology.

### 3. UI Reference Target (`assets/reference/dashboard-target.png`)
- **Dimensions:** 1254 × 1254 px
- **Purpose:** Visual and architectural blueprint used to baseline UI layout and widget styling.

---

## 🛡️ License & Copyright

All brand assets, icons, and illustrations are intellectual property of **Nguyễn Tri Bão Thắng** and released under the [MIT License](../LICENSE) for the ClearWayAI open-source project.
