from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import date, datetime
import logging
from zoneinfo import ZoneInfo

from telegram import Update

from queue_tg_bot.db import (
    create_queue_snapshot,
    create_swap_command,
    get_next_queue_snapshot_step,
    get_queue_by_lesson_params,
    has_swap_command_for_update,
    list_queue_entries,
    list_queues_for_lesson_date,
    list_users_by_last_names,
    replace_queue_entries,
    set_queue_final_message,
)
from queue_tg_bot.models import QueueEntryRecord, QueueRecord
from queue_tg_bot.poll_publisher import LESSON_TYPE_LABELS
from queue_tg_bot.telegram_client import TelegramClient

logger = logging.getLogger(__name__)


@dataclass(slots=True, frozen=True)
class SwapProcessingResult:
    processed_count: int
    rejected_count: int
    finalized_queue_ids: list[int]


@dataclass(slots=True, frozen=True)
class RejectedSwapReportItem:
    raw_text: str
    reason: str


@dataclass(slots=True, frozen=True)
class AppliedSwapReportItem:
    raw_text: str


def process_swaps_and_publish_final_queues(
    *,
    database_path,
    updates: list[Update],
    telegram_client: TelegramClient,
    group_chat_id: int,
    group_message_thread_id: int | None,
    timezone_name: str,
) -> SwapProcessingResult:
    now = datetime.now(ZoneInfo(timezone_name))
    lesson_date = now.date().isoformat()

    processed_count = 0
    rejected_count = 0
    applied_items: list[AppliedSwapReportItem] = []
    rejected_items: list[RejectedSwapReportItem] = []

    for update in updates:
        message = update.message
        if message is None or message.text is None:
            continue
        if message.chat.type not in {"group", "supergroup"}:
            continue
        if message.chat.id != group_chat_id:
            continue
        if group_message_thread_id is not None and message.message_thread_id != group_message_thread_id:
            continue
        if has_swap_command_for_update(database_path, telegram_update_id=update.update_id):
            continue
        if not message.text.strip().startswith("/swap "):
            continue

        accepted, applied_item, rejected_item = _process_single_swap_update(
            database_path=database_path,
            update=update,
            lesson_date=lesson_date,
            timezone_name=timezone_name,
        )
        if accepted:
            processed_count += 1
            if applied_item is not None:
                applied_items.append(applied_item)
        else:
            rejected_count += 1
            if rejected_item is not None:
                rejected_items.append(rejected_item)

    finalized_queue_ids = publish_final_queues_for_lesson_date(
        database_path=database_path,
        telegram_client=telegram_client,
        group_chat_id=group_chat_id,
        group_message_thread_id=group_message_thread_id,
        lesson_date=lesson_date,
        timezone_name=timezone_name,
    )
    publish_applied_swaps_report(
        telegram_client=telegram_client,
        group_chat_id=group_chat_id,
        group_message_thread_id=group_message_thread_id,
        applied_items=applied_items,
    )
    publish_rejected_swaps_report(
        telegram_client=telegram_client,
        group_chat_id=group_chat_id,
        group_message_thread_id=group_message_thread_id,
        rejected_items=rejected_items,
    )

    return SwapProcessingResult(
        processed_count=processed_count,
        rejected_count=rejected_count,
        finalized_queue_ids=finalized_queue_ids,
    )


def publish_final_queues_for_lesson_date(
    *,
    database_path,
    telegram_client: TelegramClient,
    group_chat_id: int,
    group_message_thread_id: int | None,
    lesson_date: str,
    timezone_name: str,
) -> list[int]:
    now = datetime.now(ZoneInfo(timezone_name)).isoformat()
    queue_records = list_queues_for_lesson_date(database_path, lesson_date=lesson_date)
    finalized_queue_ids: list[int] = []

    for queue_record in queue_records:
        if queue_record.status == "finalized":
            continue
        try:
            entries = list_queue_entries(database_path, queue_id=queue_record.queue_id)
            message_text = format_final_queue_message(queue_record, entries)
            sent_message = telegram_client.send_message_sync(
                chat_id=group_chat_id,
                text=message_text,
                message_thread_id=group_message_thread_id,
            )
            set_queue_final_message(
                database_path,
                queue_id=queue_record.queue_id,
                final_message_id=sent_message.message_id,
                finalized_at=now,
            )
            finalized_queue_ids.append(queue_record.queue_id)
        except Exception:
            logger.exception(
                "Failed to publish final queue. queue_id=%s subject=%s lesson_date=%s lesson_type=%s",
                queue_record.queue_id,
                queue_record.subject,
                queue_record.lesson_date.isoformat(),
                queue_record.lesson_type,
            )

    return finalized_queue_ids


def format_final_queue_message(queue_record: QueueRecord, entries: list[QueueEntryRecord]) -> str:
    header = f"Финальная очередь: {queue_record.subject} {queue_record.lesson_date:%d.%m} {LESSON_TYPE_LABELS[queue_record.lesson_type]}"
    if not entries:
        return f"{header}\n\nОчередь пуста."

    lines = [header, ""]
    carryover_count = sum(1 for entry in entries if entry.is_carryover)
    for index, entry in enumerate(entries, start=1):
        lines.append(f"{index}. {entry.last_name}")
        if carryover_count and index == carryover_count:
            lines.append("---")
    return "\n".join(lines)


def publish_rejected_swaps_report(
    *,
    telegram_client: TelegramClient,
    group_chat_id: int,
    group_message_thread_id: int | None,
    rejected_items: list[RejectedSwapReportItem],
) -> None:
    if not rejected_items:
        return

    try:
        telegram_client.send_message_sync(
            chat_id=group_chat_id,
            text=format_rejected_swaps_report(rejected_items),
            message_thread_id=group_message_thread_id,
        )
    except Exception:
        logger.exception("Failed to publish rejected swap report.")


def publish_applied_swaps_report(
    *,
    telegram_client: TelegramClient,
    group_chat_id: int,
    group_message_thread_id: int | None,
    applied_items: list[AppliedSwapReportItem],
) -> None:
    if not applied_items:
        return

    try:
        telegram_client.send_message_sync(
            chat_id=group_chat_id,
            text=format_applied_swaps_report(applied_items),
            message_thread_id=group_message_thread_id,
        )
    except Exception:
        logger.exception("Failed to publish applied swap report.")


def format_rejected_swaps_report(rejected_items: list[RejectedSwapReportItem]) -> str:
    grouped_items: OrderedDict[str, list[str]] = OrderedDict()
    for item in rejected_items:
        grouped_items.setdefault(item.reason, []).append(item.raw_text)

    lines = ["Отчет по отклоненным командам /swap:", ""]
    for index, (reason, commands) in enumerate(grouped_items.items(), start=1):
        lines.append(f"{index}. Причина: {reason}")
        for command_index, raw_text in enumerate(commands, start=1):
            lines.append(f"   {command_index}) {raw_text}")
        lines.append("")

    return "\n".join(lines).rstrip()


def format_applied_swaps_report(applied_items: list[AppliedSwapReportItem]) -> str:
    lines = ["Отчет по проведенным командам /swap:", ""]
    for index, item in enumerate(applied_items, start=1):
        lines.append(f"{index}. {item.raw_text}")
    return "\n".join(lines)


def _process_single_swap_update(
    *,
    database_path,
    update: Update,
    lesson_date: str,
    timezone_name: str,
) -> tuple[bool, AppliedSwapReportItem | None, RejectedSwapReportItem | None]:
    message = update.message
    assert message is not None
    text = message.text.strip()
    message_created_at = _resolve_message_datetime(message=message, timezone_name=timezone_name)
    processed_at = datetime.now(ZoneInfo(timezone_name)).isoformat()

    try:
        subject, lesson_date_raw, lesson_type, first_last_name, second_last_name = parse_swap_command(text)
    except ValueError as error:
        reason = str(error)
        create_swap_command(
            database_path,
            queue_id=0,
            from_user_id=message.from_user.id if message.from_user else 0,
            raw_text=text,
            subject="",
            lesson_date="",
            lesson_type="",
            first_last_name="",
            second_last_name="",
            telegram_update_id=update.update_id,
            telegram_message_id=message.message_id,
            status="rejected",
            reason=reason,
            created_at=message_created_at.isoformat(),
            processed_at=processed_at,
            step_number=None,
        )
        return False, None, RejectedSwapReportItem(raw_text=text, reason=reason)

    try:
        parsed_lesson_date = parse_lesson_date_for_swap(lesson_date_raw, timezone_name)
    except ValueError as error:
        reason = str(error)
        create_swap_command(
            database_path,
            queue_id=0,
            from_user_id=message.from_user.id if message.from_user else 0,
            raw_text=text,
            subject=subject,
            lesson_date="",
            lesson_type=lesson_type,
            first_last_name=first_last_name,
            second_last_name=second_last_name,
            telegram_update_id=update.update_id,
            telegram_message_id=message.message_id,
            status="rejected",
            reason=reason,
            created_at=message_created_at.isoformat(),
            processed_at=processed_at,
            step_number=None,
        )
        return False, None, RejectedSwapReportItem(raw_text=text, reason=reason)

    queue_record = get_queue_by_lesson_params(
        database_path,
        subject=subject,
        lesson_date=parsed_lesson_date.isoformat(),
        lesson_type=lesson_type,
    )
    if queue_record is None:
        reason = "Очередь с такими параметрами не найдена."
        create_swap_command(
            database_path,
            queue_id=0,
            from_user_id=message.from_user.id if message.from_user else 0,
            raw_text=text,
            subject=subject,
            lesson_date=parsed_lesson_date.isoformat(),
            lesson_type=lesson_type,
            first_last_name=first_last_name,
            second_last_name=second_last_name,
            telegram_update_id=update.update_id,
            telegram_message_id=message.message_id,
            status="rejected",
            reason=reason,
            created_at=datetime.now(ZoneInfo(timezone_name)).isoformat(),
            processed_at=datetime.now(ZoneInfo(timezone_name)).isoformat(),
            step_number=None,
        )
        return False, None, RejectedSwapReportItem(raw_text=text, reason=reason)

    timing_reason = _validate_swap_message_timing(
        queue_record=queue_record,
        message_created_at=message_created_at,
    )
    if timing_reason is not None:
        create_swap_command(
            database_path,
            queue_id=queue_record.queue_id,
            from_user_id=message.from_user.id if message.from_user else 0,
            raw_text=text,
            subject=subject,
            lesson_date=parsed_lesson_date.isoformat(),
            lesson_type=lesson_type,
            first_last_name=first_last_name,
            second_last_name=second_last_name,
            telegram_update_id=update.update_id,
            telegram_message_id=message.message_id,
            status="rejected",
            reason=timing_reason,
            created_at=message_created_at.isoformat(),
            processed_at=processed_at,
            step_number=None,
        )
        return False, None, RejectedSwapReportItem(raw_text=text, reason=timing_reason)

    entries = list_queue_entries(database_path, queue_id=queue_record.queue_id)
    entry_by_last_name = {entry.last_name.lower(): entry for entry in entries}
    if first_last_name.lower() not in entry_by_last_name or second_last_name.lower() not in entry_by_last_name:
        reason = "Хотя бы одна из указанных фамилий отсутствует в очереди."
        create_swap_command(
            database_path,
            queue_id=queue_record.queue_id,
            from_user_id=message.from_user.id if message.from_user else 0,
            raw_text=text,
            subject=subject,
            lesson_date=parsed_lesson_date.isoformat(),
            lesson_type=lesson_type,
            first_last_name=first_last_name,
            second_last_name=second_last_name,
            telegram_update_id=update.update_id,
            telegram_message_id=message.message_id,
            status="rejected",
            reason=reason,
            created_at=message_created_at.isoformat(),
            processed_at=processed_at,
            step_number=None,
        )
        return False, None, RejectedSwapReportItem(raw_text=text, reason=reason)

    users = list_users_by_last_names(database_path, [first_last_name, second_last_name])
    user_map = {user.last_name.lower(): user.user_id for user in users}
    sender_user_id = message.from_user.id if message.from_user else 0
    allowed_user_ids = {user_map.get(first_last_name.lower()), user_map.get(second_last_name.lower())}
    if sender_user_id not in allowed_user_ids:
        reason = "Отправитель команды не является участником указанного обмена."
        create_swap_command(
            database_path,
            queue_id=queue_record.queue_id,
            from_user_id=sender_user_id,
            raw_text=text,
            subject=subject,
            lesson_date=parsed_lesson_date.isoformat(),
            lesson_type=lesson_type,
            first_last_name=first_last_name,
            second_last_name=second_last_name,
            telegram_update_id=update.update_id,
            telegram_message_id=message.message_id,
            status="rejected",
            reason=reason,
            created_at=message_created_at.isoformat(),
            processed_at=processed_at,
            step_number=None,
        )
        return False, None, RejectedSwapReportItem(raw_text=text, reason=reason)

    first_entry = entry_by_last_name[first_last_name.lower()]
    second_entry = entry_by_last_name[second_last_name.lower()]
    swapped_entries = []
    for entry in entries:
        if entry.user_id == first_entry.user_id:
            swapped_entries.append(
                QueueEntryRecord(
                    user_id=entry.user_id,
                    last_name=entry.last_name,
                    position=second_entry.position,
                    is_carryover=entry.is_carryover,
                )
            )
        elif entry.user_id == second_entry.user_id:
            swapped_entries.append(
                QueueEntryRecord(
                    user_id=entry.user_id,
                    last_name=entry.last_name,
                    position=first_entry.position,
                    is_carryover=entry.is_carryover,
                )
            )
        else:
            swapped_entries.append(entry)

    swapped_entries.sort(key=lambda item: item.position)
    replace_queue_entries(database_path, queue_id=queue_record.queue_id, entries=swapped_entries)
    step_number = get_next_queue_snapshot_step(database_path, queue_id=queue_record.queue_id)
    command_id = create_swap_command(
        database_path,
        queue_id=queue_record.queue_id,
        from_user_id=sender_user_id,
        raw_text=text,
        subject=subject,
        lesson_date=parsed_lesson_date.isoformat(),
        lesson_type=lesson_type,
        first_last_name=first_last_name,
        second_last_name=second_last_name,
        telegram_update_id=update.update_id,
        telegram_message_id=message.message_id,
        status="applied",
        reason=None,
        created_at=message_created_at.isoformat(),
        processed_at=processed_at,
        step_number=step_number,
    )
    create_queue_snapshot(
        database_path,
        queue_id=queue_record.queue_id,
        step_number=step_number,
        created_at=processed_at,
        source_swap_command_id=command_id,
        note=text,
        entries=swapped_entries,
    )
    return True, AppliedSwapReportItem(raw_text=text), None


def parse_swap_command(text: str) -> tuple[str, str, str, str, str]:
    parts = text.split()
    if len(parts) != 7 or parts[0] != "/swap" or parts[5] != "-":
        raise ValueError("Команда /swap должна иметь формат: /swap <предмет> <дата> <тип> <фамилия1> - <фамилия2>.")
    return parts[1], parts[2], parts[3], parts[4], parts[6]


def parse_lesson_date_for_swap(raw_value: str, timezone_name: str) -> date:
    now = datetime.now(ZoneInfo(timezone_name))
    try:
        day_raw, month_raw = raw_value.split(".")
        return date(year=now.year, month=int(month_raw), day=int(day_raw))
    except (ValueError, TypeError) as error:
        raise ValueError(f"Дата {raw_value!r} имеет неверный формат. Ожидается дд.мм.") from error


def _resolve_message_datetime(*, message, timezone_name: str) -> datetime:
    if message.date is None:
        return datetime.now(ZoneInfo(timezone_name))
    return message.date.astimezone(ZoneInfo(timezone_name))


def _validate_swap_message_timing(*, queue_record: QueueRecord, message_created_at: datetime) -> str | None:
    if message_created_at < queue_record.created_at:
        return "Команда /swap отправлена раньше публикации вечерней очереди."
    if queue_record.finalized_at is not None and message_created_at >= queue_record.finalized_at:
        return "Команда /swap отправлена после публикации утренней очереди."
    return None
