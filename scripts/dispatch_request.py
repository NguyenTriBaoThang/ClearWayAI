"""Send a signed demo operator request to the local API."""

import argparse
import json
import os
import secrets
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from apps.api.src.dispatch_access import signature


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="Local API path beginning with /api/")
    parser.add_argument(
        "--body", type=Path, help="POST this JSON file, or - for stdin; otherwise GET"
    )
    parser.add_argument("--idempotency-key", default="")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    key = os.getenv("CLEARWAY_DEMO_OPERATOR_KEY", "")
    if len(key.encode()) < 32 or not args.path.startswith("/api/"):
        parser.error("Set the demo operator key and supply a local /api/ path")
    base = f"http://127.0.0.1:{args.port}"
    with urlopen(base + "/api/v2/dispatch/security/context", timeout=5) as response:
        boot = json.load(response)["instance_id"]
    body = None
    if args.body:
        body = sys.stdin.buffer.read() if args.body == Path("-") else args.body.read_bytes()
    method = "POST" if body is not None else "GET"
    stamp, nonce = str(int(time.time())), secrets.token_hex(16)
    headers = {
        "X-Dispatch-Time": stamp,
        "X-Dispatch-Nonce": nonce,
        "Content-Type": "application/json",
        "Idempotency-Key": args.idempotency_key,
        "X-Dispatch-Signature": signature(
            key, boot, method, args.path, body or b"", stamp, nonce, args.idempotency_key
        ),
    }
    request = Request(base + args.path, data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=15) as response:
            print(response.read().decode())
    except HTTPError as exc:
        parser.exit(1, f"HTTP {exc.code}: {exc.read().decode()}\n")


if __name__ == "__main__":
    main()
