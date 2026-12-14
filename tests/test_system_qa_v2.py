"""Offline robustness checks. All socket endpoints are in-memory fixtures."""

import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from apps.api.src import websocket as stream
from apps.api.src.database import DatabaseManager, SimulationRecord
from apps.api.src.routers import replay


def test_replay_uses_only_managed_local_files(tmp_path, monkeypatch):
    monkeypatch.setattr(replay, "REPLAY_DIRECTORY", tmp_path)
    fixture = tmp_path / "episode.jsonl"
    fixture.write_text("invalid", encoding="utf-8")
    for name in ("missing.jsonl", "episode.jsonl", str(fixture), "other/episode.jsonl", "x.txt"):
        with pytest.raises(HTTPException) as error:
            replay._read_local_replay(name)
        assert error.value.status_code == 422
        assert str(tmp_path) not in error.value.detail
    monkeypatch.setattr(replay.SnapshotExporter, "load_jsonl", lambda path: [path])
    assert replay._read_local_replay(fixture.name) == [fixture.resolve()]


def test_database_uses_literal_identifiers(tmp_path):
    database = DatabaseManager(db_path=tmp_path / "offline.db")
    identifier = "O'Brien_100%"
    database.create_simulation(
        SimulationRecord(identifier, "Fixture", "local", "READY", "2026-01-01T00:00:00Z")
    )
    assert database.get_simulation(identifier).simulation_id == identifier
    assert database.get_simulation("O'Brien_%") is None
    assert database.get_simulation("'") is None


def test_stalled_subscriber_does_not_block_healthy_peer(monkeypatch):
    async def scenario():
        manager = stream.WebSocketManager()
        slow, fast = AsyncMock(), AsyncMock()
        started, delivered = asyncio.Event(), asyncio.Event()

        async def stall(_):
            started.set()
            await asyncio.Event().wait()

        async def receive(_):
            delivered.set()

        slow.send_json.side_effect = stall
        fast.send_json.side_effect = receive
        await manager.connect(slow, "global")
        await manager.connect(fast, "fixture")
        first = asyncio.create_task(manager.broadcast_snapshot("fixture", {"tick": 1}))
        await asyncio.gather(started.wait(), delivered.wait())
        assert not first.done()
        assert await manager.broadcast_snapshot("fixture", {"tick": 2}) == 1
        assert await first == 1
        slow.send_json.assert_awaited_once()
        slow.close.assert_awaited_once_with(code=1013)
        assert manager.total_connections == 1
        assert fast.send_json.await_count == 2

    monkeypatch.setattr(stream, "SEND_TIMEOUT_S", 0.25)
    asyncio.run(asyncio.wait_for(scenario(), 3))


def test_operational_event_follows_in_flight_frame():
    async def scenario():
        manager = stream.WebSocketManager()
        peer = AsyncMock()
        started, resume = asyncio.Event(), asyncio.Event()

        async def send(_):
            started.set()
            await resume.wait()

        peer.send_json.side_effect = send
        await manager.connect(peer)
        first = asyncio.create_task(manager.broadcast_snapshot("fixture", {}))
        await started.wait()
        second = asyncio.create_task(manager.broadcast_event("fixture", "cancel", {}))
        await asyncio.sleep(0)
        resume.set()
        assert await asyncio.gather(first, second) == [1, 1]
        assert [call.args[0]["event"] for call in peer.send_json.await_args_list] == [
            "snapshot",
            "cancel",
        ]

    asyncio.run(asyncio.wait_for(scenario(), 3))


def test_invalid_client_data_does_not_override_subscription():
    async def scenario():
        manager = stream.WebSocketManager()
        peer = AsyncMock()
        await manager.connect(peer)
        filters = {"node_id": "n1", "vehicle_id": "a1"}
        await manager.handle_client_message(
            peer, "global", {"action": "subscribe", "filter": filters}
        )
        for options in ([], None, {"unknown": "a"}, {"node_id": "x" * 129}, {"vehicle_id": []}):
            reply = await manager.handle_client_message(
                peer, "global", {"action": "subscribe", "filter": options}
            )
            assert reply["event"] == "error"
            assert manager.get_filter(peer) == filters
        assert (await manager.handle_client_message(peer, "global", []))["event"] == "error"
        assert await manager.broadcast_snapshot("global", {"intersection_id": "n2"}) == 0
        assert await manager.broadcast_snapshot("global", {"vehicles": [{"vehicle_id": "a2"}]}) == 0
        assert (
            await manager.broadcast_snapshot(
                "global", {"intersection_id": "n1", "vehicles": [{"vehicle_id": "a1"}]}
            )
            == 1
        )

    asyncio.run(scenario())
