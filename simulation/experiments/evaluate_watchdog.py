"""T98: loss of the optimizer during a bounded intervention on the T94 network."""

import json
import subprocess
from dataclasses import asdict
from pathlib import Path

from controller.scheduler.inflow_gating import HOLD_S
from controller.scheduler.rolling_gate_drain import decide
from simulation.experiments.evaluate_inflow_gate import START, snapshot
from simulation.experiments.evaluate_joint_drain_gate import isolated_network, observation, simulate
from simulation.experiments.evaluate_rolling_gate_drain import (
    END,
    impact,
    rejoin_time,
    trip_delays,
    verify_prefix,
)

OUTPUT = Path(__file__).with_name("watchdog_results.json")


def evaluate(sumo="sumo", netconvert="netconvert"):
    profile = "early_discharge"
    seed = 98
    with isolated_network(netconvert) as (work, tree):
        lengths = {
            lane.attrib["id"]: float(lane.attrib["length"]) for lane in tree.findall("edge/lane")
        }

        def run(hold, until):
            return simulate(work, sumo, tree, seed, profile, hold, 0, "observed", until, timeout=30)

        before = run(0, START)
        grant = snapshot(before[0], tree)
        if grant["action"] != "DEFER_TURN" or grant["duration_s"] != HOLD_S:
            raise ValueError("Missing reviewed prefix")
        past = trip_delays(work)
        prefix = run(HOLD_S, START + 3)
        verify_prefix(before, prefix)
        window = observation(prefix[0], START + 3, {"action": "NOMINAL"}, True, lengths, START + 10)
        failures = {}
        for fault in (TimeoutError, FileNotFoundError):

            def unavailable(*args, fault=fault):
                raise fault()

            action, log = decide(window, "rolling", 0, unavailable)
            if (
                action
                or log["fallback"] != "KEEP_REVIEWED_PROGRAM"
                or log["reason"] not in {"TIMEOUT", "SOLVER_UNAVAILABLE"}
            ):
                raise ValueError("Unexpected decision during fault")
            failures[log["reason"]] = log["fallback"]

        # Replay only the bounded, already reviewed prefix. The T94 simulator checks both
        # phase sequences against the gateway, collision log and red time on each run.
        final = run(HOLD_S, END)
        verify_prefix(prefix, final)
        trips = trip_delays(work, 40, complete=True)
        measured = impact(*final, lengths, START, past, trips, 65, rejoin_time(profile, HOLD_S, 0))
        return {
            "mode": "ISOLATED_SUMO",
            "seed": seed,
            "version": subprocess.check_output([sumo, "--version"], text=True).splitlines()[0],
            "faults": failures,
            "fault_at_s": START + 3,
            "gate_start_s": START,
            "gate_end_s": START + HOLD_S,
            "verified_signal_steps": sum(map(len, final[1])),
            "completed": len(trips),
            "collisions": 0,
            "measured": asdict(measured),
        }


if __name__ == "__main__":
    result = json.dumps(evaluate(), indent=2, allow_nan=False)
    OUTPUT.write_text(result + "\n", encoding="utf-8")
    print(result)
