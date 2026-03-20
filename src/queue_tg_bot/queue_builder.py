from __future__ import annotations

import logging
import random
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from queue_tg_bot.db import (
    create_queue_with_entries,
    get_pending_carryover,
    list_published_poll_requests_for_publish_date,
    list_carryover_members,
    list_queue_members_by_user_ids,
    list_submitter_user_ids_by_poll_id,
    mark_carryover_applied,
    mark_poll_request_queue_built,
    set_queue_message_id,
)
from queue_tg_bot.models import PublishedPollRequest, QueueMember
from queue_tg_bot.poll_publisher import LESSON_TYPE_LABELS
from queue_tg_bot.telegram_client import TelegramClient

logger = logging.getLogger(__name__)


@dataclass(slots=True, frozen=True)
class QueueBuildResult:
    built_count: int
    built_request_ids: list[int]


def build_and_publish_queues(
    *,
    database_path,
    telegram_client: TelegramClient,
    group_chat_id: int,
    group_message_thread_id: int | None,
    timezone_name: str,
) -> QueueBuildResult:
    now = datetime.now(ZoneInfo(timezone_name))
    publish_date = now.date().isoformat()
    requests = list_published_poll_requests_for_publish_date(
        database_path,
        publish_date=publish_date,
    )

    built_request_ids: list[int] = []
    for request in requests:
        try:
            carryover_record = get_pending_carryover(
                database_path,
                subject=request.subject,
                lesson_type=request.lesson_type,
            )
            carryover_members = (
                list_carryover_members(database_path, carryover_id=carryover_record.carryover_id)
                if carryover_record is not None
                else []
            )
            carryover_user_ids = {member.user_id for member in carryover_members}

            submitter_user_ids = list_submitter_user_ids_by_poll_id(
                database_path,
                poll_id=request.poll_id,
            )
            filtered_submitter_user_ids = [
                user_id for user_id in submitter_user_ids if user_id not in carryover_user_ids
            ]
            regular_members = list_queue_members_by_user_ids(database_path, filtered_submitter_user_ids)
            known_user_ids = {member.user_id for member in regular_members} | carryover_user_ids
            unknown_user_ids = [user_id for user_id in submitter_user_ids if user_id not in known_user_ids]
            random.shuffle(regular_members)

            message_text = format_queue_message(
                request,
                carryover_members,
                regular_members,
                submitter_user_ids=submitter_user_ids,
                unknown_user_ids=unknown_user_ids,
            )
            sent_message = telegram_client.send_message_sync(
                chat_id=group_chat_id,
                text=message_text,
                message_thread_id=group_message_thread_id,
            )
            queue_id = create_queue_with_entries(
                database_path,
                poll_request_id=request.request_id,
                subject=request.subject,
                lesson_date=request.lesson_date.isoformat(),
                lesson_type=request.lesson_type,
                created_at=now.isoformat(),
                carryover_members=carryover_members,
                regular_members=regular_members,
            )
            set_queue_message_id(
                database_path,
                queue_id=queue_id,
                message_id=sent_message.message_id,
            )
            mark_poll_request_queue_built(database_path, request_id=request.request_id)
            if carryover_record is not None:
                mark_carryover_applied(
                    database_path,
                    carryover_id=carryover_record.carryover_id,
                    applied_at=now.isoformat(),
                )
            built_request_ids.append(request.request_id)
        except Exception:
            logger.exception(
                "Failed to build queue. request_id=%s subject=%s lesson_date=%s lesson_type=%s",
                request.request_id,
                request.subject,
                request.lesson_date.isoformat(),
                request.lesson_type,
            )

    return QueueBuildResult(
        built_count=len(built_request_ids),
        built_request_ids=built_request_ids,
    )


def format_queue_message(
    request: PublishedPollRequest,
    carryover_members: list[QueueMember],
    regular_members: list[QueueMember],
    *,
    submitter_user_ids: list[int],
    unknown_user_ids: list[int],
) -> str:
    header = f"Очередь: {request.subject} {request.lesson_date:%d.%m} {LESSON_TYPE_LABELS[request.lesson_type]}"
    all_members = carryover_members + regular_members
    if not submitter_user_ids and not all_members:
        return f"{header}\n\nНикто не выбрал вариант «Сдаю»."

    lines = [header, ""]
    if not all_members and unknown_user_ids:
        unknown_ids_text = ", ".join(str(user_id) for user_id in unknown_user_ids)
        return (
            f"{header}\n\n"
            "Голоса за вариант «Сдаю» были, но бот не смог построить очередь, "
            "потому что эти user id отсутствуют в справочнике пользователей:\n"
            f"{unknown_ids_text}"
        )

    for index, member in enumerate(all_members, start=1):
        lines.append(f"{index}. {member.last_name}")
        if carryover_members and index == len(carryover_members):
            lines.append("---")

    if unknown_user_ids:
        unknown_ids_text = ", ".join(str(user_id) for user_id in unknown_user_ids)
        lines.extend(
            [
                "",
                "Не удалось добавить в очередь пользователей, которых нет в справочнике:",
                unknown_ids_text,
            ]
        )
    return "\n".join(lines)
