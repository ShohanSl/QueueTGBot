from __future__ import annotations

import asyncio
from types import SimpleNamespace

from telegram.error import BadRequest, TimedOut

from queue_tg_bot.telegram_client import TelegramClient, _classify_telegram_error


def test_classify_telegram_error_recognizes_timeout_and_bad_request() -> None:
    assert _classify_telegram_error(TimedOut("timeout")) == "timeout"
    assert _classify_telegram_error(BadRequest("bad request")) == "bad_request"


def test_call_with_retry_retries_transient_errors(monkeypatch) -> None:
    client = TelegramClient("token")
    attempts = {"count": 0}

    async def fake_sleep(_seconds: float) -> None:
        return None

    async def flaky_operation() -> str:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise TimedOut("timeout")
        return "ok"

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    result = asyncio.run(client._call_with_retry("test", flaky_operation))

    stats = client.get_stats()
    assert result == "ok"
    assert attempts["count"] == 2
    assert stats.total_calls == 1
    assert stats.successful_calls == 1
    assert stats.retried_calls == 1


def test_get_all_updates_reads_all_batches(monkeypatch) -> None:
    client = TelegramClient("token")
    calls: list[tuple[int | None, int | None]] = []

    async def fake_get_updates(offset: int | None = None, *, timeout: int | None = None):
        calls.append((offset, timeout))
        if offset is None:
            return [SimpleNamespace(update_id=index) for index in range(1, 101)]
        if offset == 101:
            return [SimpleNamespace(update_id=101), SimpleNamespace(update_id=102)]
        return []

    monkeypatch.setattr(client, "get_updates", fake_get_updates)

    updates = asyncio.run(client.get_all_updates())

    assert [update.update_id for update in updates] == list(range(1, 103))
    assert calls == [(None, None), (101, 0)]
