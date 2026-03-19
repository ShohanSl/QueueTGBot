from datetime import time
from pathlib import Path

import pytest

from queue_tg_bot.carryover_service import create_carryover_from_queue
from queue_tg_bot.db import create_queue_with_entries, initialize_database, list_carryover_members
from queue_tg_bot.models import QueueMember


def test_create_carryover_from_queue_creates_tail_members(tmp_path: Path) -> None:
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    queue_id = create_queue_with_entries(
        database_path,
        poll_request_id=1,
        subject="АПК",
        lesson_date="2026-03-19",
        lesson_type="общ",
        created_at="2026-03-19T20:00:00+03:00",
        carryover_members=[],
        regular_members=[
            QueueMember(user_id=1, last_name="Иванов"),
            QueueMember(user_id=2, last_name="Петров"),
            QueueMember(user_id=3, last_name="Сидоров"),
        ],
    )

    result = create_carryover_from_queue(
        database_path=database_path,
        subject="АПК",
        lesson_date="2026-03-19",
        lesson_type="общ",
        last_passed_last_name="Иванов",
        timezone_name="Europe/Minsk",
    )

    assert result.carryover_id > 0
    assert [member.last_name for member in result.members] == ["Петров", "Сидоров"]


def test_create_carryover_from_queue_rejects_missing_last_name(tmp_path: Path) -> None:
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    create_queue_with_entries(
        database_path,
        poll_request_id=1,
        subject="АПК",
        lesson_date="2026-03-19",
        lesson_type="общ",
        created_at="2026-03-19T20:00:00+03:00",
        carryover_members=[],
        regular_members=[QueueMember(user_id=1, last_name="Иванов")],
    )

    with pytest.raises(ValueError, match="не найдена"):
        create_carryover_from_queue(
            database_path=database_path,
            subject="АПК",
            lesson_date="2026-03-19",
            lesson_type="общ",
            last_passed_last_name="Петров",
            timezone_name="Europe/Minsk",
        )
