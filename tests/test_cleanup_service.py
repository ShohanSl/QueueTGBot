from __future__ import annotations

import sqlite3
from pathlib import Path

from queue_tg_bot.cleanup_service import cleanup_old_data
from queue_tg_bot.db import (
    create_carryover,
    create_poll_request,
    create_queue_snapshot,
    create_queue_with_entries,
    initialize_database,
)
from queue_tg_bot.models import QueueEntryRecord, QueueMember


def test_cleanup_old_data_keeps_only_three_latest_queue_dates_per_subject_and_type(tmp_path: Path) -> None:
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)

    for request_id, lesson_date in enumerate(
        ["2026-03-19", "2026-03-20", "2026-03-21", "2026-03-22"],
        start=1,
    ):
        create_poll_request(
            database_path,
            subject="АПК",
            lesson_date=lesson_date,
            lesson_type="общ",
            requested_by_user_id=1,
            requested_at=f"{lesson_date}T12:00:00+03:00",
            publish_date=lesson_date,
        )
        queue_id = create_queue_with_entries(
            database_path,
            poll_request_id=request_id,
            subject="АПК",
            lesson_date=lesson_date,
            lesson_type="общ",
            created_at=f"{lesson_date}T20:00:00+03:00",
            carryover_members=[],
            regular_members=[QueueMember(user_id=request_id, last_name=f"User{request_id}")],
        )
        create_carryover(
            database_path,
            subject="АПК",
            lesson_type="общ",
            source_queue_id=queue_id,
            source_lesson_date=lesson_date,
            created_at=f"{lesson_date}T21:00:00+03:00",
            members=[QueueMember(user_id=request_id, last_name=f"User{request_id}")],
        )

    result = cleanup_old_data(database_path)

    with sqlite3.connect(database_path) as connection:
        remaining_queue_dates = [
            row[0]
            for row in connection.execute(
                """
                SELECT lesson_date
                FROM queues
                WHERE subject = 'АПК' AND lesson_type = 'общ'
                ORDER BY lesson_date
                """
            ).fetchall()
        ]
        remaining_request_ids = [
            row[0]
            for row in connection.execute(
                """
                SELECT id
                FROM poll_requests
                ORDER BY id
                """
            ).fetchall()
        ]

    assert result.deleted_request_ids == [1]
    assert remaining_queue_dates == ["2026-03-20", "2026-03-21", "2026-03-22"]
    assert remaining_request_ids == [2, 3, 4]


def test_cleanup_old_data_removes_old_manual_carryovers(tmp_path: Path) -> None:
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)

    for offset, lesson_date in enumerate(
        ["2026-03-19", "2026-03-20", "2026-03-21", "2026-03-22"],
        start=1,
    ):
        create_carryover(
            database_path,
            subject="АПК",
            lesson_type="1пг",
            source_queue_id=0,
            source_lesson_date=lesson_date,
            created_at=f"{lesson_date}T09:00:00+03:00",
            members=[QueueMember(user_id=offset, last_name=f"User{offset}")],
        )

    result = cleanup_old_data(database_path)

    with sqlite3.connect(database_path) as connection:
        remaining_dates = [
            row[0]
            for row in connection.execute(
                """
                SELECT source_lesson_date
                FROM carryovers
                WHERE subject = 'АПК' AND lesson_type = '1пг'
                ORDER BY source_lesson_date
                """
            ).fetchall()
        ]

    assert result.deleted_carryover_ids == [1]
    assert remaining_dates == ["2026-03-20", "2026-03-21", "2026-03-22"]


def test_cleanup_old_data_keeps_snapshots_only_for_latest_queue_per_subject_and_type(tmp_path: Path) -> None:
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)

    older_queue_id = create_queue_with_entries(
        database_path,
        poll_request_id=1,
        subject="АПК",
        lesson_date="2026-03-20",
        lesson_type="общ",
        created_at="2026-03-20T20:00:00+03:00",
        carryover_members=[],
        regular_members=[QueueMember(user_id=1, last_name="Иванов")],
    )
    newer_queue_id = create_queue_with_entries(
        database_path,
        poll_request_id=2,
        subject="АПК",
        lesson_date="2026-03-21",
        lesson_type="общ",
        created_at="2026-03-21T20:00:00+03:00",
        carryover_members=[],
        regular_members=[QueueMember(user_id=2, last_name="Петров")],
    )
    create_queue_snapshot(
        database_path,
        queue_id=older_queue_id,
        step_number=1,
        created_at="2026-03-20T20:10:00+03:00",
        source_swap_command_id=None,
        note="older",
        entries=[QueueEntryRecord(user_id=1, last_name="Иванов", position=1, is_carryover=False)],
    )
    create_queue_snapshot(
        database_path,
        queue_id=newer_queue_id,
        step_number=1,
        created_at="2026-03-21T20:10:00+03:00",
        source_swap_command_id=None,
        note="newer",
        entries=[QueueEntryRecord(user_id=2, last_name="Петров", position=1, is_carryover=False)],
    )

    result = cleanup_old_data(database_path)

    with sqlite3.connect(database_path) as connection:
        older_snapshot_count = connection.execute(
            "SELECT COUNT(*) FROM queue_snapshots WHERE queue_id = ?",
            (older_queue_id,),
        ).fetchone()[0]
        newer_snapshot_count = connection.execute(
            "SELECT COUNT(*) FROM queue_snapshots WHERE queue_id = ?",
            (newer_queue_id,),
        ).fetchone()[0]

    assert result.cleared_snapshot_queue_ids == [older_queue_id]
    assert older_snapshot_count == 0
    assert newer_snapshot_count == 2
