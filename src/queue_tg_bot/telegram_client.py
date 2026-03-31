from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from telegram.error import BadRequest, Conflict, Forbidden, NetworkError, RetryAfter, TelegramError, TimedOut
from telegram import Bot, Message, Update


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class TelegramClientStats:
    total_calls: int = 0
    successful_calls: int = 0
    retried_calls: int = 0
    transient_failures: int = 0
    permanent_failures: int = 0


class TelegramClient:
    GET_UPDATES_BATCH_LIMIT = 100
    GET_UPDATES_LONG_POLL_TIMEOUT = 5
    GET_UPDATES_READ_TIMEOUT = 15
    SEND_READ_TIMEOUT = 15
    CONNECT_TIMEOUT = 10
    WRITE_TIMEOUT = 15
    POOL_TIMEOUT = 15
    MAX_RETRIES = 3

    def __init__(self, bot_token: str) -> None:
        self.bot_token = bot_token
        self._stats = TelegramClientStats()

    def validate_token_presence(self) -> None:
        if not self.bot_token:
            raise ValueError("Bot token is empty.")
        logger.info("Telegram client configured.")

    async def get_updates(
        self,
        offset: int | None = None,
        *,
        timeout: int | None = None,
    ) -> list[Update]:
        async with Bot(token=self.bot_token) as bot:
            return await self._call_with_retry(
                "get_updates",
                lambda: bot.get_updates(
                    offset=offset,
                    limit=self.GET_UPDATES_BATCH_LIMIT,
                    timeout=self.GET_UPDATES_LONG_POLL_TIMEOUT if timeout is None else timeout,
                    read_timeout=self.GET_UPDATES_READ_TIMEOUT,
                    connect_timeout=self.CONNECT_TIMEOUT,
                    write_timeout=self.WRITE_TIMEOUT,
                    pool_timeout=self.POOL_TIMEOUT,
                ),
            )

    async def get_all_updates(self, offset: int | None = None) -> list[Update]:
        updates: list[Update] = []
        next_offset = offset
        request_timeout: int | None = None

        while True:
            batch = await self.get_updates(offset=next_offset, timeout=request_timeout)
            if not batch:
                return updates

            updates.extend(batch)
            if len(batch) < self.GET_UPDATES_BATCH_LIMIT:
                return updates

            next_offset = batch[-1].update_id + 1
            request_timeout = 0

    async def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        message_thread_id: int | None = None,
    ) -> Message:
        async with Bot(token=self.bot_token) as bot:
            return await self._call_with_retry(
                "send_message",
                lambda: bot.send_message(
                    chat_id=chat_id,
                    text=text,
                    message_thread_id=message_thread_id,
                    read_timeout=self.SEND_READ_TIMEOUT,
                    connect_timeout=self.CONNECT_TIMEOUT,
                    write_timeout=self.WRITE_TIMEOUT,
                    pool_timeout=self.POOL_TIMEOUT,
                ),
            )

    async def send_poll(
        self,
        chat_id: int,
        question: str,
        options: list[str],
        *,
        message_thread_id: int | None = None,
    ) -> Message:
        async with Bot(token=self.bot_token) as bot:
            return await self._call_with_retry(
                "send_poll",
                lambda: bot.send_poll(
                    chat_id=chat_id,
                    question=question,
                    options=options,
                    is_anonymous=False,
                    message_thread_id=message_thread_id,
                    read_timeout=self.SEND_READ_TIMEOUT,
                    connect_timeout=self.CONNECT_TIMEOUT,
                    write_timeout=self.WRITE_TIMEOUT,
                    pool_timeout=self.POOL_TIMEOUT,
                ),
            )

    def get_updates_sync(self, offset: int | None = None) -> list[Update]:
        return asyncio.run(self.get_updates(offset=offset))

    def get_all_updates_sync(self, offset: int | None = None) -> list[Update]:
        return asyncio.run(self.get_all_updates(offset=offset))

    def send_message_sync(
        self,
        chat_id: int,
        text: str,
        *,
        message_thread_id: int | None = None,
    ) -> Message:
        return asyncio.run(
            self.send_message(
                chat_id=chat_id,
                text=text,
                message_thread_id=message_thread_id,
            )
        )

    def send_poll_sync(
        self,
        chat_id: int,
        question: str,
        options: list[str],
        *,
        message_thread_id: int | None = None,
    ) -> Message:
        return asyncio.run(
            self.send_poll(
                chat_id=chat_id,
                question=question,
                options=options,
                message_thread_id=message_thread_id,
            )
        )

    def get_stats(self) -> TelegramClientStats:
        return TelegramClientStats(
            total_calls=self._stats.total_calls,
            successful_calls=self._stats.successful_calls,
            retried_calls=self._stats.retried_calls,
            transient_failures=self._stats.transient_failures,
            permanent_failures=self._stats.permanent_failures,
        )

    async def _call_with_retry(self, operation_name: str, operation):
        self._stats.total_calls += 1

        last_error: TelegramError | None = None
        for attempt in range(1, self.MAX_RETRIES + 1):
            try:
                result = await operation()
                self._stats.successful_calls += 1
                if attempt > 1:
                    self._stats.retried_calls += 1
                return result
            except TelegramError as error:
                last_error = error
                error_kind = _classify_telegram_error(error)
                is_transient = error_kind in {"timeout", "network", "retry_after"}
                if not is_transient or attempt == self.MAX_RETRIES:
                    if is_transient:
                        self._stats.transient_failures += 1
                    else:
                        self._stats.permanent_failures += 1
                    logger.warning(
                        "Telegram operation failed. operation=%s attempt=%s/%s kind=%s error=%s",
                        operation_name,
                        attempt,
                        self.MAX_RETRIES,
                        error_kind,
                        error,
                    )
                    raise

                delay = _retry_delay_seconds(error, attempt)
                logger.warning(
                    "Telegram transient error. operation=%s attempt=%s/%s kind=%s retry_in=%.2fs error=%s",
                    operation_name,
                    attempt,
                    self.MAX_RETRIES,
                    error_kind,
                    delay,
                    error,
                )
                await asyncio.sleep(delay)

        assert last_error is not None
        raise last_error


def _classify_telegram_error(error: TelegramError) -> str:
    if isinstance(error, RetryAfter):
        return "retry_after"
    if isinstance(error, TimedOut):
        return "timeout"
    if isinstance(error, Forbidden):
        return "forbidden"
    if isinstance(error, BadRequest):
        return "bad_request"
    if isinstance(error, Conflict):
        return "conflict"
    if isinstance(error, NetworkError):
        return "network"
    return "other"


def _retry_delay_seconds(error: TelegramError, attempt: int) -> float:
    if isinstance(error, RetryAfter):
        retry_after = error.retry_after
        if retry_after is None:
            return float(attempt)
        return min(float(retry_after), 30.0)
    return min(float(attempt), 5.0)
