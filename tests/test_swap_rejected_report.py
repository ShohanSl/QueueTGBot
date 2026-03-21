from __future__ import annotations

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from telegram import Chat, Message, Update, User

from queue_tg_bot.db import (
    create_poll_request,
    create_queue_with_entries,
    initialize_database,
    replace_users,
    set_queue_final_message,
)
from queue_tg_bot.models import QueueMember
from queue_tg_bot.swap_service import (
    AppliedSwapReportItem,
    RejectedSwapReportItem,
    format_applied_swaps_report,
    format_rejected_swaps_report,
    process_swaps_and_publish_final_queues,
)
from queue_tg_bot.user_registry import UserEntry


def _today_strings() -> tuple[str, str]:
    lesson_date = datetime.now(ZoneInfo("Europe/Minsk")).date()
    return lesson_date.isoformat(), lesson_date.strftime("%d.%m")


class FakeTelegramClient:
    def __init__(self) -> None:
        self.sent_messages: list[tuple[int, str, int | None]] = []
        self._next_message_id = 1000

    def send_message_sync(
        self,
        chat_id: int,
        text: str,
        *,
        message_thread_id: int | None = None,
    ) -> SimpleNamespace:
        self.sent_messages.append((chat_id, text, message_thread_id))
        self._next_message_id += 1
        return SimpleNamespace(message_id=self._next_message_id)


def test_format_rejected_swaps_report_groups_by_reason() -> None:
    formatted = format_rejected_swaps_report(
        [
            RejectedSwapReportItem(
                raw_text="/swap АПК 19.03 общ Иванов - Сидоров",
                reason="Хотя бы одна из указанных фамилий отсутствует в очереди.",
            ),
            RejectedSwapReportItem(
                raw_text="/swap АПК 19.03 общ Петров - Сидоров",
                reason="Хотя бы одна из указанных фамилий отсутствует в очереди.",
            ),
            RejectedSwapReportItem(
                raw_text="/swap АПК 19.03 общ Иванов - Петров",
                reason="Отправитель команды не является участником указанного обмена.",
            ),
        ]
    )

    assert "Отчет по отклоненным командам /swap:" in formatted
    assert formatted.count("Причина: Хотя бы одна из указанных фамилий отсутствует в очереди.") == 1
    assert "/swap АПК 19.03 общ Иванов - Сидоров" in formatted
    assert "/swap АПК 19.03 общ Петров - Сидоров" in formatted
    assert "Причина: Отправитель команды не является участником указанного обмена." in formatted


def test_format_applied_swaps_report_lists_commands() -> None:
    formatted = format_applied_swaps_report(
        [
            AppliedSwapReportItem(raw_text="/swap АПК 19.03 общ Иванов - Петров"),
            AppliedSwapReportItem(raw_text="/swap АПК 19.03 общ Сидоров - Петров"),
        ]
    )

    assert "Отчет по проведенным командам /swap:" in formatted
    assert "1. /swap АПК 19.03 общ Иванов - Петров" in formatted
    assert "2. /swap АПК 19.03 общ Сидоров - Петров" in formatted


def test_process_swaps_and_publish_final_queues_sends_single_grouped_report(tmp_path: Path) -> None:
    lesson_date_iso, lesson_date_text = _today_strings()
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    replace_users(
        database_path,
        [
            UserEntry(user_id=1, last_name="Иванов"),
            UserEntry(user_id=2, last_name="Петров"),
            UserEntry(user_id=3, last_name="Сидоров"),
        ],
    )
    create_poll_request(
        database_path,
        subject="АПК",
        lesson_date=lesson_date_iso,
        lesson_type="общ",
        requested_by_user_id=1,
        requested_at="2026-03-18T12:00:00+03:00",
        publish_date="2026-03-18",
    )
    create_queue_with_entries(
        database_path,
        poll_request_id=1,
        subject="АПК",
        lesson_date=lesson_date_iso,
        lesson_type="общ",
        created_at="2026-03-18T20:00:00+03:00",
        carryover_members=[],
        regular_members=[
            QueueMember(user_id=1, last_name="Иванов"),
            QueueMember(user_id=2, last_name="Петров"),
        ],
    )

    telegram_client = FakeTelegramClient()
    updates = [
            _build_swap_update(
                update_id=1,
                message_id=10,
                user_id=99,
                text=f"/swap АПК {lesson_date_text} общ Иванов - Петров",
            ),
            _build_swap_update(
                update_id=2,
                message_id=11,
                user_id=1,
                text=f"/swap АПК {lesson_date_text} общ Иванов - Смирнов",
            ),
            _build_swap_update(
                update_id=3,
                message_id=12,
                user_id=2,
                text=f"/swap АПК {lesson_date_text} общ Петров - Смирнов",
            ),
        ]

    result = process_swaps_and_publish_final_queues(
        database_path=database_path,
        updates=updates,
        telegram_client=telegram_client,
        group_chat_id=-100123,
        group_message_thread_id=None,
        timezone_name="Europe/Minsk",
    )

    assert result.processed_count == 0
    assert result.rejected_count == 3
    assert len(telegram_client.sent_messages) == 2

    final_queue_message = telegram_client.sent_messages[0][1]
    rejected_report = telegram_client.sent_messages[1][1]

    assert f"Финальная очередь: АПК {lesson_date_text} Общее занятие" in final_queue_message
    assert "Отчет по отклоненным командам /swap:" in rejected_report
    assert rejected_report.count("Причина: Хотя бы одна из указанных фамилий отсутствует в очереди.") == 1
    assert f"/swap АПК {lesson_date_text} общ Иванов - Смирнов" in rejected_report
    assert f"/swap АПК {lesson_date_text} общ Петров - Смирнов" in rejected_report
    assert "Причина: Отправитель команды не является участником указанного обмена." in rejected_report


def test_process_swaps_accepts_case_insensitive_subject_type_and_last_names(tmp_path: Path) -> None:
    lesson_date_iso, lesson_date_text = _today_strings()
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    replace_users(
        database_path,
        [
            UserEntry(user_id=1, last_name="Иванов"),
            UserEntry(user_id=2, last_name="Петров"),
        ],
    )
    create_poll_request(
        database_path,
        subject="АПК",
        lesson_date=lesson_date_iso,
        lesson_type="общ",
        requested_by_user_id=1,
        requested_at="2026-03-18T12:00:00+03:00",
        publish_date="2026-03-18",
    )
    create_queue_with_entries(
        database_path,
        poll_request_id=1,
        subject="АПК",
        lesson_date=lesson_date_iso,
        lesson_type="общ",
        created_at="2026-03-18T20:00:00+03:00",
        carryover_members=[],
        regular_members=[
            QueueMember(user_id=1, last_name="Иванов"),
            QueueMember(user_id=2, last_name="Петров"),
        ],
    )

    telegram_client = FakeTelegramClient()
    updates = [
            _build_swap_update(
                update_id=1,
                message_id=10,
                user_id=1,
                text=f"/swap апк {lesson_date_text} ОБЩ иВАНОВ - пЕТРОВ",
                message_date="2026-03-18T20:10:00+03:00",
            ),
        ]

    result = process_swaps_and_publish_final_queues(
        database_path=database_path,
        updates=updates,
        telegram_client=telegram_client,
        group_chat_id=-100123,
        group_message_thread_id=None,
        timezone_name="Europe/Minsk",
    )

    assert result.processed_count == 1
    assert result.rejected_count == 0
    assert len(telegram_client.sent_messages) == 2
    assert "1. Петров" in telegram_client.sent_messages[0][1]
    assert "2. Иванов" in telegram_client.sent_messages[0][1]
    assert "Отчет по проведенным командам /swap:" in telegram_client.sent_messages[1][1]


def test_process_swaps_filters_updates_and_publication_by_configured_topic(tmp_path: Path) -> None:
    lesson_date_iso, lesson_date_text = _today_strings()
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    replace_users(
        database_path,
        [
            UserEntry(user_id=1, last_name="Иванов"),
            UserEntry(user_id=2, last_name="Петров"),
        ],
    )
    create_poll_request(
        database_path,
        subject="АПК",
        lesson_date=lesson_date_iso,
        lesson_type="общ",
        requested_by_user_id=1,
        requested_at="2026-03-18T12:00:00+03:00",
        publish_date="2026-03-18",
    )
    create_queue_with_entries(
        database_path,
        poll_request_id=1,
        subject="АПК",
        lesson_date=lesson_date_iso,
        lesson_type="общ",
        created_at="2026-03-18T20:00:00+03:00",
        carryover_members=[],
        regular_members=[
            QueueMember(user_id=1, last_name="Иванов"),
            QueueMember(user_id=2, last_name="Петров"),
        ],
    )

    telegram_client = FakeTelegramClient()
    updates = [
            _build_swap_update(
                update_id=1,
                message_id=10,
                user_id=1,
                text=f"/swap АПК {lesson_date_text} общ Иванов - Петров",
                message_thread_id=42,
                message_date="2026-03-18T20:10:00+03:00",
            ),
            _build_swap_update(
                update_id=2,
                message_id=11,
                user_id=1,
                text=f"/swap АПК {lesson_date_text} общ Иванов - Петров",
                message_thread_id=99,
                message_date="2026-03-18T20:11:00+03:00",
            ),
        ]

    result = process_swaps_and_publish_final_queues(
        database_path=database_path,
        updates=updates,
        telegram_client=telegram_client,
        group_chat_id=-100123,
        group_message_thread_id=42,
        timezone_name="Europe/Minsk",
    )

    assert result.processed_count == 1
    assert result.rejected_count == 0
    assert len(telegram_client.sent_messages) == 2
    assert telegram_client.sent_messages[0][2] == 42
    assert telegram_client.sent_messages[1][2] == 42


def test_process_swaps_rejects_command_sent_before_evening_queue_publication(tmp_path: Path) -> None:
    lesson_date_iso, lesson_date_text = _today_strings()
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    replace_users(
        database_path,
        [
            UserEntry(user_id=1, last_name="Иванов"),
            UserEntry(user_id=2, last_name="Петров"),
        ],
    )
    create_poll_request(
        database_path,
        subject="АПК",
        lesson_date=lesson_date_iso,
        lesson_type="общ",
        requested_by_user_id=1,
        requested_at="2026-03-18T12:00:00+03:00",
        publish_date="2026-03-18",
    )
    create_queue_with_entries(
        database_path,
        poll_request_id=1,
        subject="АПК",
        lesson_date=lesson_date_iso,
        lesson_type="общ",
        created_at="2026-03-18T20:00:00+03:00",
        carryover_members=[],
        regular_members=[
            QueueMember(user_id=1, last_name="Иванов"),
            QueueMember(user_id=2, last_name="Петров"),
        ],
    )

    telegram_client = FakeTelegramClient()
    updates = [
        _build_swap_update(
            update_id=1,
            message_id=10,
            user_id=1,
            text=f"/swap АПК {lesson_date_text} общ Иванов - Петров",
            message_date="2026-03-18T19:59:00+03:00",
        ),
    ]

    result = process_swaps_and_publish_final_queues(
        database_path=database_path,
        updates=updates,
        telegram_client=telegram_client,
        group_chat_id=-100123,
        group_message_thread_id=None,
        timezone_name="Europe/Minsk",
    )

    assert result.processed_count == 0
    assert result.rejected_count == 1
    assert len(telegram_client.sent_messages) == 2
    assert "Финальная очередь:" in telegram_client.sent_messages[0][1]
    assert "раньше публикации вечерней очереди" in telegram_client.sent_messages[1][1]


def test_process_swaps_rejects_command_sent_after_morning_final_queue_publication(tmp_path: Path) -> None:
    lesson_date_iso, lesson_date_text = _today_strings()
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    replace_users(
        database_path,
        [
            UserEntry(user_id=1, last_name="Иванов"),
            UserEntry(user_id=2, last_name="Петров"),
        ],
    )
    create_poll_request(
        database_path,
        subject="АПК",
        lesson_date=lesson_date_iso,
        lesson_type="общ",
        requested_by_user_id=1,
        requested_at="2026-03-18T12:00:00+03:00",
        publish_date="2026-03-18",
    )
    queue_id = create_queue_with_entries(
        database_path,
        poll_request_id=1,
        subject="АПК",
        lesson_date=lesson_date_iso,
        lesson_type="общ",
        created_at="2026-03-18T20:00:00+03:00",
        carryover_members=[],
        regular_members=[
            QueueMember(user_id=1, last_name="Иванов"),
            QueueMember(user_id=2, last_name="Петров"),
        ],
    )
    set_queue_final_message(
        database_path,
        queue_id=queue_id,
        final_message_id=1234,
        finalized_at="2026-03-19T08:05:00+03:00",
    )

    telegram_client = FakeTelegramClient()
    updates = [
        _build_swap_update(
            update_id=1,
            message_id=10,
            user_id=1,
            text=f"/swap АПК {lesson_date_text} общ Иванов - Петров",
            message_date="2026-03-19T08:06:00+03:00",
        ),
    ]

    result = process_swaps_and_publish_final_queues(
        database_path=database_path,
        updates=updates,
        telegram_client=telegram_client,
        group_chat_id=-100123,
        group_message_thread_id=None,
        timezone_name="Europe/Minsk",
    )

    assert result.processed_count == 0
    assert result.rejected_count == 1
    assert len(telegram_client.sent_messages) == 1
    assert "после публикации утренней очереди" in telegram_client.sent_messages[0][1]


def _build_swap_update(
    *,
    update_id: int,
    message_id: int,
    user_id: int,
    text: str,
    message_thread_id: int | None = None,
    message_date: str | None = None,
) -> Update:
    user = User(id=user_id, first_name="User", is_bot=False)
    chat = Chat(id=-100123, type="group")
    message = Message(
        message_id=message_id,
        date=datetime.fromisoformat(message_date) if message_date is not None else datetime.now(ZoneInfo("Europe/Minsk")),
        chat=chat,
        from_user=user,
        text=text,
        message_thread_id=message_thread_id,
    )
    return Update(update_id=update_id, message=message)
