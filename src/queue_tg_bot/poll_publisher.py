from __future__ import annotations

import logging

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from queue_tg_bot.db import list_pending_poll_requests_for_publish_date, mark_poll_request_published
from queue_tg_bot.models import PendingPollRequest
from queue_tg_bot.telegram_client import TelegramClient

logger = logging.getLogger(__name__)


LESSON_TYPE_LABELS = {
    "общ": "Общее занятие",
    "1пг": "Первая подгруппа",
    "2пг": "Вторая подгруппа",
}


@dataclass(slots=True, frozen=True)
class PublishResult:
    published_count: int
    published_request_ids: list[int]


def publish_pending_polls(
    *,
    database_path,
    telegram_client: TelegramClient,
    group_chat_id: int,
    group_message_thread_id: int | None,
    timezone_name: str,
) -> PublishResult:
    now = datetime.now(ZoneInfo(timezone_name))
    publish_date = now.date().isoformat()
    requests = list_pending_poll_requests_for_publish_date(
        database_path,
        publish_date=publish_date,
    )

    published_request_ids: list[int] = []
    for request in requests:
        try:
            question = build_poll_question(request)
            poll_message = telegram_client.send_poll_sync(
                chat_id=group_chat_id,
                question=question,
                options=["Сдаю", "Не сдаю"],
                message_thread_id=group_message_thread_id,
            )
            mark_poll_request_published(
                database_path,
                request_id=request.request_id,
                poll_id=poll_message.poll.id,
                poll_message_id=poll_message.message_id,
                published_at=now.isoformat(),
            )
            published_request_ids.append(request.request_id)
        except Exception:
            logger.exception(
                "Failed to publish poll request. request_id=%s subject=%s lesson_date=%s lesson_type=%s",
                request.request_id,
                request.subject,
                request.lesson_date.isoformat(),
                request.lesson_type,
            )

    return PublishResult(
        published_count=len(published_request_ids),
        published_request_ids=published_request_ids,
    )


def build_poll_question(request: PendingPollRequest) -> str:
    lesson_type_label = LESSON_TYPE_LABELS[request.lesson_type]
    return f"{request.subject} {request.lesson_date:%d.%m} {lesson_type_label}"
