"""T110 must keep a passing simulation separate from field clearance."""

import pytest

from scripts.final_acceptance import MODULES, inventory, passed, rendering, verdict


def test_gate_never_grants_live_authority_from_local_results():
    record = {
        "modules": {name: {"local_tests": "PASS"} for name in MODULES},
        "tests": {"suite": {"passed": 1, "failed": [], "skipped": []}},
        "offline_checks": dict.fromkeys(
            [
                "installation",
                "smoke",
                "browser",
                "player",
                "web",
                "documentation",
                "benchmark",
                "rendering",
                "dependency_review",
                "operator_acceptance",
                "visual_acceptance",
                "regression",
            ],
            "PASS",
        ),
    }
    assert verdict(record) == {"PRODUCT_RELEASE_READY": True, "LIVE_INTEGRATION_READY": False}
    for key in list(record["offline_checks"]):
        record["offline_checks"][key] = "BLOCKED_RESOURCE"
        assert not verdict(record)["PRODUCT_RELEASE_READY"], key
        record["offline_checks"][key] = "PASS"
    del record["modules"]["safety"]
    assert not verdict(record)["PRODUCT_RELEASE_READY"]


def test_missing_or_skipped_tests_do_not_pass():
    assert not passed({})
    assert not passed({"suite": {"passed": 4, "failed": [], "skipped": ["smoke"]}})
    assert not passed({"suite": {"passed": 4, "failed": ["regression"], "skipped": []}})
    missing = inventory({})
    assert all(row["local_tests"] == "FAIL" for row in missing.values())
    assert all(len(row["sha256_lf"]) == 3 for row in missing.values())
    assert set(range(87, 110)) <= {task for _, _, task in MODULES.values()}


def test_gate_preserves_render_limits_and_worst_sample():
    frame = {"cpuRenderMs": 8, "calls": 60, "triangles": 25000}
    assert not rendering({"fps": 55, "samples": [frame]})["failed"]
    result = rendering({"fps": 54.99, "samples": [frame, dict(frame, calls=61)]})
    assert result["failed"] == ["min_acceptable_fps", "max_draw_calls"]
    with pytest.raises(ValueError):
        rendering({"fps": 60, "samples": []})


def test_review_package_matches_checked_local_evidence():
    import json

    from scripts.final_acceptance import LEDGER, log, verify
    from scripts.package_release import manifest_content, verify_deliverables

    record = json.loads(log(LEDGER))
    verify(record)
    manifest = manifest_content(verify_deliverables())
    assert manifest["offline_zip"]["sha256"] == record["offline_zip_sha256"]
    for name, value in record["decision"].items():
        assert manifest[name] == value
    record["decision"]["LIVE_INTEGRATION_READY"] = True
    with pytest.raises(ValueError, match="Inconsistent release"):
        verify(record)
