from datetime import date, time
from pathlib import Path

from queue_tg_bot.admin_service import AdminUpdateHandler
from queue_tg_bot.db import create_poll_request, initialize_database
from queue_tg_bot.models import ScheduleConfig, TimeWindow


def _schedule() -> ScheduleConfig:
    return ScheduleConfig(
        create_window=TimeWindow(start=time(12, 0), end=time(13, 0)),
        build_queue_window=TimeWindow(start=time(20, 0), end=time(21, 0)),
        finalize_window=TimeWindow(start=time(8, 0), end=time(8, 20)),
    )


def test_delete_request_allows_non_pending_status(tmp_path: Path) -> None:
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    create_poll_request(
        database_path,
        subject="АПК",
        lesson_date="2026-03-20",
        lesson_type="общ",
        requested_by_user_id=1,
        requested_at="2026-03-18T10:00:00+03:00",
        publish_date="2026-03-19",
    )

    import sqlite3

    with sqlite3.connect(database_path) as connection:
        connection.execute("UPDATE poll_requests SET status = 'published' WHERE id = 1")
        connection.commit()

    handler = AdminUpdateHandler(
        database_path=database_path,
        admin_password="secret",
        timezone_name="Europe/Minsk",
        schedule=_schedule(),
    )

    response = handler._handle_delete_request_command(1, ["1"])

    assert "Заявка удалена." in response
    assert "Статус удаленной заявки: published" in response
