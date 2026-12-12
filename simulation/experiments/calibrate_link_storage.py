"""Measure stationary longitudinal pitches of the spillback fixture vehicle classes."""

import argparse
import json
import math
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLEET = "simulation/scenarios/corridor_spillback_emergency.rou.xml"
OUTPUT = ROOT / "data/calibration/v2/sumo_storage.json"


def measure(sumo: str, netconvert: str) -> dict:
    types = ET.parse(ROOT / FLEET).getroot().findall("vType")
    pitches = {}
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        (work / "nodes.xml").write_text(
            '<nodes><node id="a" x="0" y="0"/><node id="b" x="500" y="0"/></nodes>'
        )
        (work / "edges.xml").write_text(
            '<edges><edge id="test" from="a" to="b" numLanes="1" speed="16.67"/></edges>'
        )
        subprocess.run(
            [netconvert, "-n", "nodes.xml", "-e", "edges.xml", "-o", "net.xml"],
            cwd=work,
            check=True,
            capture_output=True,
        )
        for kind in types:
            name = kind.attrib["id"]
            routes = ET.Element("routes")
            routes.append(kind)
            ET.SubElement(routes, "route", id="route", edges="test")
            for i in range(8):
                vehicle = ET.SubElement(
                    routes, "vehicle", id=f"v{i}", type=name, route="route", depart=str(i * 3)
                )
                if i == 0:
                    ET.SubElement(vehicle, "stop", lane="test_0", endPos="450", duration="300")
            ET.ElementTree(routes).write(work / "routes.xml")
            subprocess.run(
                [
                    sumo,
                    "-n",
                    "net.xml",
                    "-r",
                    "routes.xml",
                    "--step-length",
                    "0.5",
                    "--seed",
                    "73",
                    "--end",
                    "150",
                    "--fcd-output",
                    "positions.xml",
                    "--precision",
                    "4",
                    "--no-step-log",
                ],
                cwd=work,
                check=True,
                capture_output=True,
            )
            last = ET.parse(work / "positions.xml").getroot().findall("timestep")[-1]
            vehicles = last.findall("vehicle")
            if len(vehicles) != 8 or any(float(v.attrib["speed"]) > 0.01 for v in vehicles):
                raise ValueError(f"Incomplete stopped cohort for {name}")
            positions = sorted(float(v.attrib["pos"]) for v in vehicles)
            max_pitch = max(b - a for a, b in zip(positions, positions[1:], strict=False))
            design = float(kind.attrib["length"]) + float(kind.attrib["minGap"])
            pitches[name] = {
                "observed_max_pitch_m": round(max_pitch, 4),
                "pitch_m": math.ceil(max(round(max_pitch, 4), design) * 100 - 1e-9) / 100,
                "pairs": len(positions) - 1,
            }
    return {
        "profile": "SUMO_SPILLBACK_SINGLE_FILE_V1",
        "source": FLEET,
        "mode": "SUMO",
        "sumo_version": subprocess.check_output([sumo, "--version"], text=True).splitlines()[0],
        "seed": 73,
        "simulation_time_s": float(last.attrib["time"]),
        "classes": pitches,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sumo", default="sumo")
    parser.add_argument("--netconvert", default="netconvert")
    args = parser.parse_args()
    OUTPUT.write_text(
        json.dumps(measure(args.sumo, args.netconvert), indent=2) + "\n", encoding="utf-8"
    )
