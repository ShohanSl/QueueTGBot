from pathlib import Path

from queue_tg_bot.db import (
    create_carryover,
    create_poll_request,
    create_queue_snapshot,
    create_queue_with_entries,
    create_swap_command,
    delete_poll_request_by_id,
    initialize_database,
    mark_poll_request_published,
    replace_users,
    save_poll_answer,
)
from queue_tg_bot.models import QueueEntryRecord, QueueMember
from queue_tg_bot.user_registry import UserEntry


def test_delete_poll_request_by_id_removes_related_entities(tmp_path: Path) -> None:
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
        lesson_date="2026-03-19",
        lesson_type="общ",
        requested_by_user_id=1,
        requested_at="2026-03-18T12:00:00+03:00",
        publish_date="2026-03-18",
    )
    mark_poll_request_published(
        database_path,
        request_id=1,
        poll_id="poll-1",
        poll_message_id=100,
        published_at="2026-03-18T12:10:00+03:00",
    )
    save_poll_answer(
        database_path,
        poll_id="poll-1",
        user_id=1,
        option_ids=[0],
        answered_at="2026-03-18T12:20:00+03:00",
    )
    queue_id = create_queue_with_entries(
        database_path,
        poll_request_id=1,
        subject="АПК",
        lesson_date="2026-03-19",
        lesson_type="общ",
        created_at="2026-03-18T20:00:00+03:00",
        carryover_members=[],
        regular_members=[QueueMember(user_id=1, last_name="Иванов")],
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
        telegram_update_id=1,
        telegram_message_id=1,
        status="rejected",
        reason="test",
        created_at="2026-03-19T08:00:00+03:00",
        processed_at="2026-03-19T08:00:00+03:00",
        step_number=None,
    )
    create_queue_snapshot(
        database_path,
        queue_id=queue_id,
        step_number=1,
        created_at="2026-03-19T08:00:00+03:00",
        source_swap_command_id=1,
        note="test",
        entries=[QueueEntryRecord(user_id=1, last_name="Иванов", position=1, is_carryover=False)],
    )
    create_carryover(
        database_path,
        subject="АПК",
        lesson_type="общ",
        source_queue_id=queue_id,
        source_lesson_date="2026-03-19",
        created_at="2026-03-19T09:00:00+03:00",
        members=[QueueMember(user_id=1, last_name="Иванов")],
    )

    deleted = delete_poll_request_by_id(database_path, request_id=1)

    assert deleted is True
