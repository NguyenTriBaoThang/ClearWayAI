"""T107 · bind the T84 trials to verified YOLO output and an in-memory LED bench."""

import base64
import hashlib
import io
import json
import time
from itertools import pairwise

from PIL import Image

from controller.hardware.esp32_bridge import HardwareMode, VirtualESP32Emulator
from controller.routing.gis_router import HCMCRoadGraph
from simulation.experiments import export_operator_demo as demo

OUTPUT = demo.OUTPUT.with_name("integration.js")
PREFIX = "window.clearwayIntegration = "
COLORS = {"G": "GREEN", "y": "YELLOW", "r": "RED"}


def led_replay(frames):
    """Map only the measured arterial movement. Cross-street LEDs remain red."""
    device = VirtualESP32Emulator()
    result = []
    for seq, (signals, *_) in enumerate(frames, 1):
        if len(signals) != 5 or set(signals) - COLORS.keys():
            raise ValueError("Unknown SUMO phase")
        nodes = {
            node: {"ew": COLORS[signals[i]], "ns": "RED"} for i, node in enumerate(device.node_ids)
        }
        packet = {
            "cmd": "PHASE_UPDATE",
            "seq": seq,
            "timestamp_ms": int(time.time() * 1000),
            "nodes": nodes,
        }
        ack = json.loads(device.process_incoming_frame(json.dumps(packet)))
        if ack.get("seq") != seq or not ack.get("mmu_ok") or ack.get("nodes_updated") != 4:
            raise ValueError("LED update rejected")
        shown = "".join(device.nodes[n].ew_color.value[0] for n in device.node_ids)
        if shown != signals[:4].upper() or any(
            n.ns_color.value != "RED" for n in device.nodes.values()
        ):
            raise ValueError("LED state mismatch")
        result.append(shown)
    device.tick(device.last_heartbeat_timestamp + device.watchdog_threshold_sec + 0.1)
    if device.mode != HardwareMode.AUTONOMOUS_FALLBACK or any(
        n.ew_color.value == n.ns_color.value == "GREEN" for n in device.nodes.values()
    ):
        raise ValueError("Watchdog failed")
    return {
        "mode": "EMULATOR",
        "ids": device.node_ids,
        "frames": result,
        "timeout": device.mode.value,
    }


def camera_replay(camera):
    from ai.detection.camera_perception import MODEL, MODEL_DIR, detect

    if camera["mode"] != "DEMO_FIXTURE":
        raise ValueError("Only the pinned synthetic camera is allowed")
    frames = []
    for encoded in camera["frames"]:
        with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True))) as image:
            boxes = [
                {"box": d.bbox, "label": d.class_name, "score": d.confidence} for d in detect(image)
            ]
            frames.append(boxes)
    manifest = json.loads((MODEL_DIR / "weights_manifest.json").read_bytes())
    return {
        "source": "YOLO_INFERENCE",
        "model": MODEL,
        "sha256": manifest["camera_detectors"][MODEL]["sha256"],
        "frames": frames,
    }


def graph_legs(route):
    graph = HCMCRoadGraph()
    legs = []
    for i, (start, end) in enumerate(pairwise(route["points"])):
        leg = graph.compute_route(*start, *end, route_version=i + 1)
        if leg.edge_ids != route["edges"][i]:
            raise ValueError("Route mismatch")
        legs.append({"edges": leg.edge_ids, "eta_s": round(leg.free_flow_eta_sec, 1)})
    return legs


def export():
    raw = demo.OUTPUT.read_text(encoding="utf8").strip()
    data = json.loads(raw.removeprefix(demo.PREFIX).removesuffix(";"))
    if json.loads(json.dumps(demo.export())) != data:
        raise ValueError("Fresh SUMO pair differs from T84")
    return {
        "mode": data["mode"],
        "seed": data["seed"],
        "recorded": data["recorded"],
        "demand": data["demand"],
        "recording_sha256": hashlib.sha256(raw.encode()).hexdigest(),
        "legs": graph_legs(data["route"]),
        "led": led_replay(data["runs"]["B4"]["frames"]),
        "camera": camera_replay(data["camera"]),
    }


if __name__ == "__main__":
    result = export()
    OUTPUT.write_text(
        PREFIX + json.dumps(result, allow_nan=False, separators=(",", ":")) + ";\n", encoding="utf8"
    )
    print(
        "ACK frames",
        len(result["led"]["frames"]),
        "YOLO boxes",
        [len(f) for f in result["camera"]["frames"]],
    )
