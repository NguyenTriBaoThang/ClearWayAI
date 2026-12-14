# ClearWayAI - Baseline Signal Controllers & Benchmark Protocols (`simulation/baselines`)

Các bộ đối chứng ban đầu có phạm vi riêng. Xem định nghĩa B0–B6 ở T105 trước khi so số liệu. [Hướng dẫn V2](../../docs/v2/task-reports/T105.md)

Kiểm tra từ gốc dự án trong môi trường phát triển đã cài phụ thuộc.

```bash
python -m pytest -o addopts= -q --import-mode=importlib tests/test_baselines_and_benchmarks.py
```

## V2 scope

The [T83 runner](../experiments/benchmark_v2.py) maps the old B3ClearWayController to B2. V2 labels B3, B4 and B5 refer to dispatch-aware extensions, bounded gating and uncertainty checks respectively. Use [the paired report](../../docs/v2/task-reports/T83.md) when comparing policies.

> **Standardized Baseline Traffic Signal Controllers (B0, B1, B2) for Fair Empirical Benchmarking**

---

## 1. Overview

To scientifically validate the efficacy of ClearWayAI's moving-horizon predictive pre-clearance algorithm (Phase F), this module provides **three standardized baseline controllers** implemented under identical simulation conditions, network geometry, demand patterns, and random seeds.

```mermaid
flowchart TD
    subgraph Baselines ["Baseline Comparison Models"]
        B0["B0: Fixed-Time (Webster)<br/>No Actuation, No Preemption"]
        B1["B1: Reactive Local (Opticom)<br/>100m Optical/Loop Trigger"]
        B2["B2: Corridor Coordination<br/>Static Green-Wave Lockout"]
    end
    
    subgraph Target ["Proposed Model (Phase F)"]
        B3["ClearWay AI<br/>Moving-Horizon Predictive Pre-Clearance"]
    end
```

---

## 2. Baseline Controllers Specification

### Baseline B0: Fixed-Time Signal Control (`b0_fixed_time.py`)
- **Theory:** Standard pre-timed Webster signal timing based on historical arrival counts.
- **Cycle Time:** $72\text{ s}$ fixed cycle (EB/WB Green: $35\text{ s}$, Yellow: $4\text{ s}$, All-Red: $2\text{ s}$, NB/SB Green: $25\text{ s}$, Yellow: $4\text{ s}$, All-Red: $2\text{ s}$).
- **Priority Logic:** **None.** Emergency vehicles must queue behind standard traffic and obey red lights.
- **Role:** Pure negative control baseline representing uncoordinated, non-prioritized urban arteries.

### Baseline B1: Reactive Local Preemption (`b1_reactive.py`)
- **Theory:** Traditional localized optical/strobe preemption (e.g., 3M Opticom, Priority One).
- **Trigger:** Proximity detector activates when an emergency vehicle is detected $100\text{ m}$ upstream of an intersection stopline ($X_i - 100\text{ m} \le X_{\text{EV}} \le X_i + 15\text{ m}$).
- **Behavior:** Forces early transition of cross-streets to yellow ($4\text{ s}$) $\to$ all-red ($2\text{ s}$) $\to$ Emergency Arterial Green ($35\text{ s}$).
- **Drawbacks:**
  - Localized with zero corridor-wide foresight: downstream queues are not drained in advance.
  - Abrupt phase truncation creates secondary shockwaves on cross-streets.

### Baseline B2: Corridor Coordination Green-Wave (`b2_corridor.py`)
- **Theory:** Traditional arterial green-wave corridor lockout.
- **Trigger:** Activates when an emergency vehicle enters the western corridor gate ($X_{\text{EV}} \ge -150\text{ m}$).
- **Behavior:** All 4 intersections along the arterial (Nodes A–D) are locked to Arterial Green for the entire duration of the transit ($> 50\text{ s}$).
- **Drawbacks:**
  - Prolonged red lock on cross-streets causes massive secondary delays and queue spillback.
  - Standing queues are not actively cleared before ambulance arrival, leading to congestion blockades.

---

[Matched results and limitations](../../docs/v2/task-reports/T105.md)
