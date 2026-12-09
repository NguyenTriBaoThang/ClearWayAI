"""Unit tests for ClearWayAI V2 upgrade foundation and feature flag safety (T61)."""

from pathlib import Path

from apps.api.src.config import Settings


def test_v2_feature_flags_default_disabled():
    """All V2 feature flags must default to False to preserve V1 behavior."""
    cfg = Settings()
    assert cfg.V2_DISPATCH_ENABLED is False
    assert cfg.V2_GIS_ROUTING_ENABLED is False
    assert cfg.V2_CAMERA_INGESTION_ENABLED is False
    assert cfg.V2_ROLLING_SCHEDULER_ENABLED is False
    assert cfg.V2_DRAIN_GATE_ENABLED is False


def test_v2_real_actuator_permanently_disabled():
    """Real public signal actuator must be strictly disabled."""
    cfg = Settings()
    assert cfg.SIMULATION_ONLY is True
    assert cfg.V2_REAL_ACTUATOR_ENABLED is False


def test_v2_foundation_docs_exist():
    """Verify required T61 V2 foundation documents exist."""
    repo_root = Path(__file__).resolve().parent.parent
    required = [
        "docs/v2/audit.md",
        "docs/v2/architecture.md",
        "docs/v2/roadmap.md",
        "docs/v2/COMPLETION_MATRIX.md",
        "docs/v2/task-reports/T61.md",
    ]
    for rel in required:
        p = repo_root / rel
        assert p.exists() and p.stat().st_size > 100, f"Missing or empty V2 doc: {rel}"
