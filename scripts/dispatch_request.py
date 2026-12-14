"""Send a signed operator request to the local API."""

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
    shadow = args.path.startswith("/api/v2/shadow/")
    if shadow and (
        args.body
        or args.idempotency_key
        or args.path
        not in {
            "/api/v2/shadow/audit",
            "/api/v2/shadow/camera/sample",
            "/api/v2/shadow/phase/sample",
            "/api/v2/shadow/gps/sample",
        }
    ):
        parser.error("Shadow supports only audit and sample reads")
    env = "CLEARWAY_SHADOW_OPERATOR_KEY" if shadow else "CLEARWAY_DEMO_OPERATOR_KEY"
    key = os.getenv(env, "")
    if len(key.encode()) < 32 or not args.path.startswith("/api/"):
        parser.error(f"Set {env} and supply a local /api/ path")
    base = f"http://127.0.0.1:{args.port}"
    context = "/api/v2/shadow/status" if shadow else "/api/v2/dispatch/security/context"
    with urlopen(base + context, timeout=5) as response:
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
