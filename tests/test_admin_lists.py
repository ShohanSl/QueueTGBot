from __future__ import annotations

from datetime import time
from pathlib import Path

from queue_tg_bot.admin_service import AdminUpdateHandler
from queue_tg_bot.db import create_carryover, create_queue_with_entries, initialize_database
from queue_tg_bot.models import QueueMember, ScheduleConfig, TimeWindow


def _schedule() -> ScheduleConfig:
    return ScheduleConfig(
        create_window=TimeWindow(start=time(12, 0), end=time(13, 0)),
        build_queue_window=TimeWindow(start=time(20, 0), end=time(21, 0)),
        finalize_window=TimeWindow(start=time(8, 0), end=time(8, 20)),
    )


def test_show_carryovers_returns_saved_lists(tmp_path: Path) -> None:
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    create_carryover(
        database_path,
        subject="АПК",
        lesson_type="общ",
        source_queue_id=0,
        source_lesson_date="2026-03-19",
        created_at="2026-03-19T09:00:00+03:00",
        members=[
            QueueMember(user_id=1, last_name="Иванов"),
            QueueMember(user_id=2, last_name="Петров"),
        ],
    )

    handler = AdminUpdateHandler(
        database_path=database_path,
        admin_password="secret",
        timezone_name="Europe/Minsk",
        schedule=_schedule(),
    )

    response = handler._handle_authorized_admin(1, "/show_carryovers")

    assert "Сохраненные переносы:" in response
    assert "[1] АПК 19.03 общ | создано: 19.03 09:00 | статус: pending" in response
    assert "1. Иванов" in response
    assert "2. Петров" in response


def test_show_queues_returns_saved_lists(tmp_path: Path) -> None:
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    create_queue_with_entries(
        database_path,
        poll_request_id=1,
        subject="АПК",
        lesson_date="2026-03-19",
        lesson_type="1пг",
        created_at="2026-03-18T20:00:00+03:00",
        carryover_members=[QueueMember(user_id=1, last_name="Иванов")],
        regular_members=[QueueMember(user_id=2, last_name="Петров")],
    )

    handler = AdminUpdateHandler(
        database_path=database_path,
        admin_password="secret",
        timezone_name="Europe/Minsk",
        schedule=_schedule(),
    )

    response = handler._handle_authorized_admin(1, "/show_queues")

    assert "Сохраненные очереди:" in response
    assert "[1] АПК 19.03 1пг | создано: 18.03 20:00 | статус: published" in response
    assert "1. Иванов" in response
    assert "---" in response
    assert "2. Петров" in response
