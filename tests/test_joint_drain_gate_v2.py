"""Decision and replay contracts for the isolated joint controller."""

import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from controller.scheduler.joint_drain_gate import (
    FORECASTS,
    Action,
    Costs,
    Projection,
    UnsafeProgram,
    Window,
    choose,
)
from simulation.experiments.evaluate_joint_drain_gate import (
    check_max_red,
    evaluate,
    side_observations,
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
        side_queue_upper=4,
        side_storage=30,
        pedestrian_clear=True,
        priority_clear=True,
        nominal_reviewed=True,
    )


def outcome(delay, veto=None):
    return Projection(Costs(delay, 0, 0, 0, 0), veto)


def test_minimizes_worst_feasible_joint_action(window):
    def project(action, scenario, remaining):
        assert remaining > 0
        if action == Action(6, 6):
            return outcome(0 if scenario == FORECASTS[0] else 15)
        if action == Action(6, 0):
            return outcome(4)
        return outcome(10)

    selected, log = choose(window, "joint", project)
    assert selected == Action(6, 0) and log["reason"] == "LOWEST_WORST_CASE"
    assert all(set(row["projections"]) == set(FORECASTS) for row in log["candidates"])
    assert log["candidates"][-1]["worst_objective"] == 120


@pytest.mark.parametrize(
    ("changes", "denied", "reason"),
    [
        ({"receiving_free_m": None}, Action(6, 0), "DOWNSTREAM_CAPACITY"),
        ({"receiving_free_m": 59}, Action(6, 0), "DOWNSTREAM_CAPACITY"),
        ({"side_queue_upper": 30}, Action(6, 0), "SIDE_STORAGE"),
        ({"side_oldest_s": 48}, Action(6, 0), "SIDE_WAIT_LIMIT"),
        ({"remaining_nominal_green_s": 10, "side_oldest_s": 38}, Action(6, 0), "SIDE_WAIT_LIMIT"),
        ({"pedestrian_clear": None}, Action(6, 6), "CLEARANCE_UNVERIFIED"),
        ({"priority_clear": False}, Action(0, 6), "CLEARANCE_UNVERIFIED"),
        ({"now": 49, "observed_at": 48.5}, Action(0, 6), "NO_CURRENT_T74_GRANT"),
        ({"drain_at_boundary": False}, Action(6, 0), "DRAIN_GREEN_ENDED"),
        ({"observed_at": 40}, Action(6, 6), "STALE_OBSERVATION"),
    ],
)
def test_mask_excludes_unsafe_actions_before_scoring(window, changes, denied, reason):
    seen = set()

    def project(action, scenario, remaining):
        seen.add(action)
        return outcome(0)

    _, log = choose(replace(window, **changes), "joint", project)
    assert denied not in seen
    assert any(row["veto"] == reason for row in log["candidates"])


def test_infeasible_and_rejected_predictions_leave_no_override(window):
    for issue in ("WAIT_LIMIT", "PROGRAM_CONFLICT", "MISSING_COST"):

        def rejected(*args, issue=issue):
            if issue == "PROGRAM_CONFLICT":
                raise UnsafeProgram("GREEN_CONFLICT")
            if issue == "MISSING_COST":
                return outcome(float("nan"))
            return outcome(1, issue)

        selected, log = choose(window, "joint", rejected)
        assert selected is None and log["status"] == "BLOCKED" and log["reason"] == "INFEASIBLE"
        assert all(row["veto"] for row in log["candidates"])
    selected, _ = choose(replace(window, nominal_reviewed=False), "fixed_gating", None)
    assert selected is None


def test_deadline_discards_partial_optimum_and_falls_back(window):
    clock = iter([0, 0, 1, 1, 2, 2, 3, 3, 10])
    selected, log = choose(
        window, "joint", lambda *_: outcome(1), budget_s=9, clock=lambda: next(clock)
    )
    assert selected == Action(0, 6) and log["reason"] == "TIMEOUT_T74_FALLBACK"

    def timeout(*_):
        raise TimeoutError

    second = replace(window, now=49, observed_at=48.5)
    assert choose(second, "joint", timeout)[0] == Action()
    assert choose(window, "no_gating", None)[0] == Action()
    assert choose(window, "fixed_gating", None)[0] == Action(0, 6)


def test_timeout_respects_a_fallback_veto_already_observed(window):
    def forecast(action, *_):
        if action == Action(0, 6):
            return outcome(0, "PREDICTED_SIDE_WAIT")
        if action.extend_drain_s:
            raise TimeoutError
        return outcome(5)

    selected, log = choose(window, "joint", forecast)
    assert selected == Action() and log["reason"] == "TIMEOUT_T74_FALLBACK"


def test_red_limit_across_cycle_boundary():
    with pytest.raises(ValueError, match="maximum red"):
        check_max_red([(55, "rG"), (10, "Gr"), (50, "rG")])


def test_stopped_car_at_side_entrance_counts_once_per_lane():
    waits = {}
    vehicles = {
        "lead": {"lane": "edge_sa_to_a_0", "pos": "10", "speed": "0"},
        "rear": {"lane": "edge_sa_to_a_0", "pos": "4.6", "speed": "0"},
        "moving": {"lane": "edge_sb_to_b_0", "pos": "5", "speed": "4"},
    }
    queues, spill, longest = side_observations(vehicles, waits)
    assert (queues["edge_sa_to_a_0"], spill, longest) == (2, 1, 0.5)
    assert Costs(1, 2, spill, 4, 3).objective() == 40


def test_real_sumo_replans_with_fresh_observations():
    sumo, netconvert = shutil.which("sumo"), shutil.which("netconvert")
    if not sumo or not netconvert:
        pytest.skip("SUMO and netconvert are required on PATH for the physical replay")
    result = evaluate(
        sumo, netconvert, seeds=(75,), profiles=("early_discharge",), policies=("joint",)
    )
    first, second = result["runs"][0]["decisions"]
    assert first["observation"]["gate_decision"]["action"] == "DEFER_TURN"
    assert first["selected"]["extend_drain_s"] == 6
    assert (
        second["at_sim_s"] == 59
        and second["observation"]["receiving_free_m"] < second["observation"]["admission_upper_m"]
    )
    assert second["selected"] == {"extend_drain_s": 0, "defer_turn_s": 0}


def test_matched_sumo_replays_and_rolling_decision_logs():
    artifact = (
        Path(__file__).resolve().parents[1] / "simulation/experiments/joint_drain_gate_results.json"
    )
    runs = json.loads(artifact.read_text(encoding="utf-8"))["runs"]
    for profile in ("early_discharge", "busy_exit"):
        for seed in (75, 76, 77):
            paired = [r for r in runs if (r["profile"], r["seed"]) == (profile, seed)]
            assert {r["policy"] for r in paired} == {"no_gating", "fixed_gating", "joint"}
            assert len({r["demand_sha256"] for r in paired}) == 1
            for r in paired:
                m = r["measured"]
                assert (
                    Costs(**{k: m[k] for k in Costs.__dataclass_fields__}).objective()
                    == m["objective"]
                )
                assert r["tripinfo"]["inserted"] == 40
                assert [d["at_sim_s"] for d in r["decisions"]] == [
                    43,
                    59 if profile == "early_discharge" else 49,
                ]
                for decision in r["decisions"]:
                    if r["policy"] == "joint":
                        assert decision["reason"] == "LOWEST_WORST_CASE"
                        feasible = [c for c in decision["candidates"] if c["veto"] is None]
                        assert (
                            decision["selected"]
                            == min(feasible, key=lambda c: c["worst_objective"])["action"]
                        )
