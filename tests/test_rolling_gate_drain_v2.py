"""Rolling horizon, fail-closed masks and SUMO replay integrity for T94."""

import json
import shutil
from dataclasses import asdict, replace
from itertools import product

import pytest

from controller.scheduler.joint_drain_gate import FORECASTS, Action, UnsafeProgram, Window
from controller.scheduler.rolling_gate_drain import POLICIES, Impact, decide, veto
from simulation.experiments.evaluate_joint_drain_gate import check_max_red
from simulation.experiments.evaluate_rolling_gate_drain import (
    BOUNDS,
    OUTPUT,
    PROFILES,
    evaluate,
    verify_prefix,
)


@pytest.fixture
def window():
    return Window(
        now=43,
        observed_at=42.5,
        gate_decision={"action": "DEFER_TURN", "start_sim_s": 43, "duration_s": 6},
        drain_at_boundary=True,
        receiving_free_m=100,
        admission_upper_m=60,
        side_oldest_s=5,
        side_queue_upper=3,
        side_storage=30,
        pedestrian_clear=True,
        priority_clear=True,
        nominal_reviewed=True,
    )


def cost(delay=0):
    return Impact(delay, 1, 2, 3, 4, 5)


def test_cost_and_robust_prefix(window):
    assert cost(10).score() == 167

    def project(plan, scenario, remaining):
        assert 0 < remaining <= 15
        if plan == Action(12, 6):
            return cost(4)
        return cost(1 if scenario == FORECASTS[0] else 8)

    prefix, log = decide(window, "rolling", 0, project)
    assert log["selected"] == asdict(Action(12, 6)) and prefix == Action(6, 6)
    first = replace(window, remaining_nominal_green_s=10)
    assert decide(first, "rolling", 0, project)[0] == Action(0, 6)
    changed = replace(window, now=49, observed_at=48.5, receiving_free_m=0)
    assert decide(changed, "rolling", 6, project)[0] is None
    assert veto(window, Action(12, 0), 6) == "OUTSIDE_PROGRAM"
    assert decide(window, "rolling", 0, lambda *_: cost())[0] == Action()


@pytest.mark.parametrize("policy", POLICIES)
@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"receiving_free_m": 0}, "DOWNSTREAM_CAPACITY"),
        ({"receiving_free_m": None}, "DOWNSTREAM_CAPACITY"),
        ({"admission_upper_m": 101}, "DOWNSTREAM_CAPACITY"),
        ({"side_queue_upper": 30}, "SIDE_STORAGE"),
        ({"side_oldest_s": 55}, "SIDE_WAIT_LIMIT"),
        ({"observed_at": 42}, "STALE_OBSERVATION"),
        ({"pedestrian_clear": False}, "CLEARANCE_UNVERIFIED"),
        ({"pedestrian_clear": None}, "CLEARANCE_UNVERIFIED"),
        ({"priority_clear": False}, "CLEARANCE_UNVERIFIED"),
        ({"nominal_reviewed": False}, "NO_REVIEWED_PROGRAM"),
    ],
)
def test_no_unsafe_approval(window, policy, change, reason):
    action, log = decide(
        replace(window, **change), policy, 0, lambda *_: pytest.fail("unsafe rollout")
    )
    assert action is log["committed"] is log["selected"] is None
    assert {c["rejected"] for c in log["candidates"]} == {reason}
    assert log["fallback"] == (
        "STOP_REPLAY" if "nominal_reviewed" in change else "KEEP_REVIEWED_PROGRAM"
    )


def test_projection_vetoes_and_timeout_discard_partial_scores(window):
    def reject(plan, scenario, _):
        if scenario == FORECASTS[0]:
            return cost()
        if plan.defer_turn_s:
            raise UnsafeProgram("FORECAST_SIDE_STORAGE")
        return cost(float("nan"))

    action, log = decide(window, "rolling", 0, reject)
    assert action is None and {row["rejected"] for row in log["candidates"]} == {
        "FORECAST_SIDE_STORAGE",
        "INCOMPLETE_COST",
    }

    def slow(plan, *_):
        if plan != Action():
            raise TimeoutError
        return cost()

    action, log = decide(window, "rolling", 0, slow)
    assert log["candidates"][0]["worst_score"] == cost().score()
    assert (
        action is None and log["reason"] == "TIMEOUT" and log["fallback"] == "KEEP_REVIEWED_PROGRAM"
    )
    assert decide(window, "rolling", 0, lambda *_: pytest.fail("No budget"), budget_s=0)[0] is None


def test_long_extension_needs_a_safe_intermediate_program(window):
    def forecast(plan, *_):
        if plan.extend_drain_s == 6:
            raise UnsafeProgram("UNSAFE_RECOVERY")
        return cost(10 if plan.extend_drain_s == 0 else 1)

    action, log = decide(window, "rolling", 0, forecast)
    assert action == Action()
    assert log["candidates"][-1]["rejected"] == "UNVERIFIED_SHORTER_PROGRAM"


def test_expired_grant_and_ended_green_cannot_be_restarted(window):
    expired = replace(window, now=49, observed_at=48.5, drain_at_boundary=False)

    def nominal_only(plan, *_):
        assert plan == Action()
        return cost()

    action, log = decide(expired, "rolling", 0, nominal_only)
    assert action == Action()
    assert {row["rejected"] for row in log["candidates"]} == {
        None,
        "DRAIN_GREEN_ENDED",
        "NO_CURRENT_T74_GRANT",
    }


def test_budget_counts_time_spent_in_final_forecast(window):
    ticks = iter([0, 0, 1, 1, 2])
    action, log = decide(
        window, "fixed_gating", 0, lambda *_: cost(), budget_s=2, clock=lambda: next(ticks)
    )
    assert action is None and log["reason"] == "TIMEOUT"


def test_rejects_modified_history_and_red_across_cycle():
    history = ({0: {}}, [{0: "r"}])
    for changed in [({0: {"car": {}}}, [{0: "r"}]), ({0: {}}, [{0: "G"}])]:
        with pytest.raises(UnsafeProgram, match="HISTORY_CHANGED"):
            verify_prefix(history, changed)
    with pytest.raises(ValueError, match="maximum red"):
        check_max_red([(51, "r"), (12, "G"), (4, "y"), (50, "r")])


def test_paired_evidence_and_all_approvals():
    data = json.loads(OUTPUT.read_bytes())
    assert data["mode"] == "ISOLATED_SUMO" and data["source"] == "SUMO"
    runs = data["runs"]
    assert len(runs) == 54
    for profile, seed, band in product(PROFILES, (94, 95, 96), BOUNDS):
        group = [r for r in runs if r["profile"] == profile and r["seed"] == seed]
        assert len({r["demand_sha256"] for r in group}) == 1
        group = [r for r in group if r["band"] == band]
        assert {r["policy"] for r in group} == set(POLICIES)
        for run in group:
            assert run["completed"] == (16 if profile == "clear_exit" else 40)
            measured = run["measured"].copy()
            assert measured.pop("score") == Impact(**measured).score()
            extra = gate = 0
            assert len(run["decisions"]) >= 2
            for log in run["decisions"]:
                window = Window(**log["observation"])
                available = [c for c in log["candidates"] if c["rejected"] is None]
                for row in available:
                    assert set(row["forecast"]) == set(FORECASTS)
                    assert veto(window, Action(**row["plan"]), extra) is None
                    for item in row["forecast"].values():
                        fields = item.copy()
                        assert fields.pop("score") == Impact(**fields).score()
                    assert row["worst_score"] == max(f["score"] for f in row["forecast"].values())
                if log["reason"] == "TIMEOUT":
                    # The reference includes a real deadline miss. Partial rankings never win.
                    assert log["fallback"] == "KEEP_REVIEWED_PROGRAM"
                    assert log["selected"] is log["committed"] is None
                    continue
                if not available:
                    assert log["reason"] == "INFEASIBLE"
                    assert log["selected"] is log["committed"] is None
                    continue
                assert log["selected"] == min(available, key=lambda c: c["worst_score"])["plan"]
                step = Action(**log["committed"])
                assert not veto(window, step, extra)
                assert any(c["plan"] == log["committed"] for c in available)
                assert not step.extend_drain_s or (
                    step.extend_drain_s == 6 and not window.remaining_nominal_green_s
                )
                gate += step.defer_turn_s
                extra += step.extend_drain_s
            assert run["gate_s"] == gate <= 6 and run["extra_drain_s"] == extra <= 12


def test_physical_sumo_comparison():
    if not all(shutil.which(cmd) for cmd in ("sumo", "netconvert")):
        pytest.skip("SUMO and netconvert are required")
    result = evaluate(seeds=(94,), profiles=("clear_exit",), bands=("narrow",))
    assert len(result["runs"]) == 3
    assert all(run["completed"] == 16 for run in result["runs"])
    reference = json.loads(OUTPUT.read_bytes())
    if result["sumo_version"] == reference["sumo_version"]:
        assert result["runs"] == reference["runs"][:3]
