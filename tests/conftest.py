"""Signed HTTP client for tests that exercise the demo dispatch operator role."""

import secrets
import time

import pytest
from fastapi.testclient import TestClient

from apps.api.src import dispatch_access


@pytest.fixture(autouse=True)
def isolated_mission_store(monkeypatch, tmp_path):
    monkeypatch.setenv("CLEARWAY_DISPATCH_JOURNAL", str(tmp_path / "dispatch.sqlite3"))


@pytest.fixture
def operator_client(monkeypatch):
    from apps.api.src.main import app

    key = secrets.token_hex(32)
    monkeypatch.setenv("CLEARWAY_DEMO_OPERATOR_KEY", key)
    authority = dispatch_access.OperatorAccess()
    monkeypatch.setattr(dispatch_access, "access", authority)

    def sign(request):
        stamp, nonce = str(int(time.time())), secrets.token_hex(16)
        mac = dispatch_access.signature(
            key,
            authority.boot,
            request.method,
            request.url.path,
            request.content,
            stamp,
            nonce,
            request.headers.get("idempotency-key", ""),
        )
        request.headers.update(
            {"X-Dispatch-Time": stamp, "X-Dispatch-Nonce": nonce, "X-Dispatch-Signature": mac}
        )

    def create_client():
        client = TestClient(app)
        client.event_hooks["request"].append(sign)
        return client

    return create_client
