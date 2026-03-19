from __future__ import annotations

from datetime import time
from pathlib import Path

from queue_tg_bot.admin_service import AdminUpdateHandler
from queue_tg_bot.db import (
    create_queue_snapshot,
    create_queue_with_entries,
    create_swap_command,
    initialize_database,
    list_queue_entries,
)
from queue_tg_bot.models import QueueEntryRecord, QueueMember, ScheduleConfig, TimeWindow


def _schedule() -> ScheduleConfig:
    return ScheduleConfig(
        create_window=TimeWindow(start=time(12, 0), end=time(13, 0)),
        build_queue_window=TimeWindow(start=time(20, 0), end=time(21, 0)),
        finalize_window=TimeWindow(start=time(8, 0), end=time(8, 20)),
    )


def test_rollback_command_restores_queue_entries_from_selected_step(tmp_path: Path) -> None:
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    queue_id = create_queue_with_entries(
        database_path,
        poll_request_id=1,
        subject="АПК",
        lesson_date="2026-03-19",
        lesson_type="общ",
        created_at="2026-03-18T20:00:00+03:00",
        carryover_members=[],
        regular_members=[
            QueueMember(user_id=1, last_name="Иванов"),
            QueueMember(user_id=2, last_name="Петров"),
        ],
    )
    create_swap_command(
        database_path,
        queue_id=queue_id,
        from_user_id=1,
        raw_text="/swap АПК 19.03 общ Иванов - Петров",
        subject="АПК",
        lesson_date="2026-03-19",
        lesson_type="общ",
        first_last_name="Иванов",
        second_last_name="Петров",
        telegram_update_id=100,
        telegram_message_id=200,
        status="applied",
        reason=None,
        created_at="2026-03-19T08:00:00+03:00",
        processed_at="2026-03-19T08:00:00+03:00",
        step_number=1,
    )
    create_queue_snapshot(
        database_path,
        queue_id=queue_id,
        step_number=1,
        created_at="2026-03-19T08:00:00+03:00",
        source_swap_command_id=1,
        note="/swap АПК 19.03 общ Иванов - Петров",
        entries=[
            QueueEntryRecord(user_id=2, last_name="Петров", position=1, is_carryover=False),
            QueueEntryRecord(user_id=1, last_name="Иванов", position=2, is_carryover=False),
        ],
    )

    handler = AdminUpdateHandler(
        database_path=database_path,
        admin_password="secret",
        timezone_name="Europe/Minsk",
        schedule=_schedule(),
    )

    response = handler._handle_rollback_command(1, ["АПК", "19.03", "общ", "0"])
    entries = list_queue_entries(database_path, queue_id=queue_id)

    assert "Откат очереди выполнен." in response
    assert "Шаг: 0/1" in response
    assert "1. Иванов" in response
    assert "2. Петров" in response
    assert [entry.last_name for entry in entries] == ["Иванов", "Петров"]


def test_rollback_command_rejects_missing_step(tmp_path: Path) -> None:
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    create_queue_with_entries(
        database_path,
        poll_request_id=1,
        subject="АПК",
        lesson_date="2026-03-19",
        lesson_type="общ",
        created_at="2026-03-18T20:00:00+03:00",
        carryover_members=[],
        regular_members=[QueueMember(user_id=1, last_name="Иванов")],
    )

    handler = AdminUpdateHandler(
        database_path=database_path,
        admin_password="secret",
        timezone_name="Europe/Minsk",
        schedule=_schedule(),
    )

    response = handler._handle_rollback_command(1, ["АПК", "19.03", "общ", "1"])

    assert "Команда /rollback отклонена." in response
    assert "шаг 1 для этой очереди не найден" in response.lower()
