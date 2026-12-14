"""Generate, approve and audit one isolated multi-EV SUMO exercise at node A."""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from controller.scheduler.inflow_gating import ALL_RED_S, YELLOW_S
from controller.scheduler.mission_arbitration import FLEET, MOVEMENTS, Batch, dimensions, schedule
from simulation.experiments.evaluate_inflow_gate import STEP, audit_trace, install_program
from simulation.experiments.evaluate_joint_drain_gate import check_max_red, isolated_network

OUTPUT = Path(__file__).with_name("mission_arbitration_results.json")


def binary(name: str) -> str:
    root = Path(__file__).resolve().parents[2]
    home = Path(os.getenv("SUMO_HOME") or root / ".venv/Lib/site-packages/sumo")
    program = shutil.which(name, path=str(home / "bin")) or shutil.which(name)
    if not program:
        raise FileNotFoundError("Local SUMO and netconvert required")
    return program


def demand(work, tree, slots):
    root = ET.Element("routes")
    staged = set()
    for slot in slots:
        vehicle = slot["vehicle"]
        size = dimensions()[FLEET[vehicle]]
        ET.SubElement(
            root,
            "vType",
            {k: str(v) for k, v in size.items()},
            id=vehicle,
            vClass="emergency",
            sigma="0",
            tau="1",
            maxSpeed="13.89",
            speedFactor="1",
        )
    for slot in slots:
        vehicle = slot["vehicle"]
        origin, _, exit_edge = slot["segments"]
        length = float(tree.find(f"edge[@id='{origin}']/lane").attrib["length"])
        # Simultaneous arrivals queue at red. Followers on the same approach wait
        # at the upstream dispatch bay and are charged for their entire staging time.
        depart = slot["start_s"] if origin in staged else 0
        staged.add(origin)
        car = ET.SubElement(
            root,
            "vehicle",
            id=vehicle,
            type=vehicle,
            depart=str(depart),
            departLane="0",
            departPos=str(length - 7),
            departSpeed="0",
            arrivalPos="30",
        )
        ET.SubElement(car, "route", edges=f"{origin} {exit_edge}")
    root[:] = sorted(root, key=lambda e: float(e.get("depart", "-1")))
    ET.ElementTree(root).write(work / "routes.xml")


def measure(work, slots, phases, end):
    states = audit_trace(work / "a.xml", phases, end)
    collisions = len(ET.parse(work / "collisions.xml").findall("collision"))
    if collisions:
        raise ValueError("Collision in isolated run")
    trips = {t.attrib["id"]: t.attrib for t in ET.parse(work / "trips.xml").iter("tripinfo")}
    booked = {s["vehicle"]: s for s in slots}
    if trips.keys() != booked.keys():
        raise ValueError("Incomplete trip set")
    entered: dict[str, float] = {}
    trace = ET.parse(work / "fcd.xml").getroot()
    if [float(step.attrib["time"]) for step in trace] != sorted(states):
        raise ValueError("Incomplete position trace")
    overlaps = 0
    exited = set()
    for step in trace:
        stamp = float(step.attrib["time"])
        occupying = []
        for car in step:
            vehicle = car.attrib["id"]
            slot = booked[vehicle]
            lane = car.attrib["lane"]
            if lane.startswith(slot["segments"][0] + "_"):
                continue
            if lane.startswith(slot["segments"][2] + "_"):
                exited.add(vehicle)
            elif not lane.startswith(":node_a_"):
                raise ValueError("Unexpected route segment")
            if not slot["start_s"] <= stamp < slot["end_s"]:
                raise ValueError("Movement outside its reservation")
            entered.setdefault(vehicle, stamp)
            occupying.append(vehicle)
        overlaps += int(len(occupying) > 1)
    if overlaps or exited != booked.keys():
        raise ValueError("Overlapping or incomplete protected movements")
    reports = []
    for slot in slots:
        key = slot["vehicle"]
        trip = trips[key]
        depart, arrival, loss = (float(trip[k]) for k in ("depart", "arrival", "timeLoss"))
        if not (
            key in entered
            and 0 <= depart <= entered[key] <= arrival <= slot["end_s"]
            and math.isfinite(loss)
            and loss >= 0
        ):
            raise ValueError("Incomplete or late emergency trip")
        reports.append(
            {
                "vehicle": key,
                "entered_s": entered[key],
                "arrival_s": arrival,
                "staging_s": depart,
                "time_loss_s": loss,
                "delay_s": round(depart + loss, 3),
            }
        )
    delays = [r["delay_s"] for r in reports]
    return {
        "trips": reports,
        "max_delay_s": max(delays),
        "delay_gap_s": round(max(delays) - min(delays), 3),
        "max_wait_scheduled": max(s["start_s"] for s in slots),
        "collisions": collisions,
        "overlaps": overlaps,
        "verified_tls_steps": len(states),
    }


def exercise(batch: Batch, approved: dict | None = None, seed: int = 97) -> dict:
    """Recompile and compare the exact proposal before starting an approved run."""
    with isolated_network(binary("netconvert")) as (work, tree):
        widths = {
            e.attrib["id"]: min(float(lane.attrib["width"]) for lane in e.findall("lane"))
            for e in tree.findall("edge")
            if e.attrib["id"].startswith("edge_")
        }
        plan = schedule(batch, widths)
        if not plan["slots"]:
            if approved is not None:
                raise ValueError("No approved slot")
            return plan | {"as_of": time.time()}
        stages = [(MOVEMENTS[s["approach"]][0], s["green_s"]) for s in plan["stages"]]
        phases = install_program(tree, "node_a", stages)
        check_max_red(phases)
        plan.update(
            seed=seed, phases=[list(p) for p in phases], yellow_s=YELLOW_S, all_red_s=ALL_RED_S
        )
        if approved is None:
            return plan | {"as_of": time.time()}
        if plan != {k: v for k, v in approved.items() if k != "as_of"}:
            raise ValueError("Proposal changed")
        tree.write(work / "case.net.xml")
        demand(work, tree, plan["slots"])
        end = int(sum(t for t, _ in phases))
        subprocess.run(
            [
                binary("sumo"),
                "-n",
                "case.net.xml",
                "-r",
                "routes.xml",
                "-a",
                "log.xml",
                "--step-length",
                str(STEP),
                "--seed",
                str(seed),
                "--end",
                str(end),
                "--collision.check-junctions",
                "true",
                "--collision-output",
                "collisions.xml",
                "--time-to-teleport",
                "-1",
                "--tripinfo-output",
                "trips.xml",
                "--fcd-output",
                "fcd.xml",
                "--no-step-log",
            ],
            cwd=work,
            check=True,
            capture_output=True,
            timeout=15,
        )
        return plan | {
            "as_of": time.time(),
            "status": "COMPLETED",
            "observed": measure(work, plan["slots"], phases, end),
        }


def evaluate():
    results = []
    for name, directions in (
        ("crossing", ["WEST", "SOUTH"]),
        ("opposing", ["WEST", "EAST"]),
        ("shared", ["WEST", "WEST", "SOUTH"]),
        ("three", ["SOUTH", "NORTH", "EAST"]),
        ("cancelled", ["WEST", "WEST", "EAST"]),
        ("expired", ["NORTH", "SOUTH", "WEST"]),
        ("deadlock", ["WEST", "EAST", "SOUTH"]),
    ):
        batch = Batch.model_validate(
            {
                "mode": "SIMULATION",
                "max_wait_s": 5 if name == "deadlock" else 60,
                "requests": [
                    {
                        "vehicle": vehicle,
                        "approach": direction,
                        "priority": priority,
                        "expires_s": 0 if name == "expired" and i == 0 else 90,
                        "cancelled": name == "cancelled" and i == 1,
                    }
                    for i, (vehicle, direction, priority) in enumerate(
                        zip(FLEET, directions, (2, 1, 3), strict=False)
                    )
                ],
            }
        )
        proposal = exercise(batch)
        result = exercise(batch, proposal) if proposal["slots"] else proposal
        results.append(
            {
                "case": name,
                "approval": "OFFLINE_TEST_FIXTURE" if proposal["slots"] else None,
                **result,
            }
        )
        print(name, result["status"], result.get("observed"))
    OUTPUT.write_text(json.dumps(results, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    evaluate()
