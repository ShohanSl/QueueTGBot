from pathlib import Path

from queue_tg_bot.carryover_service import create_manual_carryover
from queue_tg_bot.db import initialize_database, replace_users
from queue_tg_bot.user_registry import UserEntry


def test_create_manual_carryover_replaces_previous_pending_one(tmp_path: Path) -> None:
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

    first = create_manual_carryover(
        database_path=database_path,
        subject="АПК",
        lesson_type="общ",
        last_names=["Иванов", "Петров"],
        timezone_name="Europe/Minsk",
    )
    second = create_manual_carryover(
        database_path=database_path,
        subject="АПК",
        lesson_type="общ",
        last_names=["Сидоров"],
        timezone_name="Europe/Minsk",
    )

    assert [member.last_name for member in first.members] == ["Иванов", "Петров"]
    assert [member.last_name for member in second.replaced_members] == ["Иванов", "Петров"]
    assert [member.last_name for member in second.members] == ["Сидоров"]
