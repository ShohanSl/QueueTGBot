from __future__ import annotations

import asyncio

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
