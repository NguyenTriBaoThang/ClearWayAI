"""Export a sanitized T88 offline sample. Never load deployment grants or poll a field camera."""

import argparse
import json
from pathlib import Path

from fastapi import Response
from fastapi.encoders import jsonable_encoder

from apps.api.src.camera_providers import CameraPolicy
from apps.api.src.routers.cameras import Catalog, list_cameras


def sample() -> dict:
    catalog = Catalog(CameraPolicy(), [])
    replay_ids = {
        source.fallback_id
        for source in catalog.sources.values()
        if source.rights_status == "BLOCKED_EXTERNAL" and source.fallback_id
    }
    for source_id in sorted(replay_ids):
        if catalog.sources[source_id].source_type != "REPLAY":
            raise ValueError("Expected the reviewed local replay")
        stream = catalog.streams[source_id]
        observation, _ = stream.observe(False)
        if observation["status"] != "OK" or observation["mode"] != "DEMO_FIXTURE":
            raise ValueError("Local playback failed")
    rows = list_cameras(Response(), catalog)
    return jsonable_encoder(
        {
            "scope": "OFFLINE_REGISTRY_CHECK",
            "corridor": "T79 Dien Bien Phu",
            "verified_field_coverage": None,
            "remote_requests": 0,
            "sources": [
                {
                    **row["health"],
                    "rights_status": row["rights_status"],
                    "fallback_id": row["fallback_id"],
                }
                for row in rows
            ],
        }
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    content = json.dumps(sample(), ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(content + "\n", encoding="utf8", newline="\n")
    else:
        print(content)


if __name__ == "__main__":
    main()
