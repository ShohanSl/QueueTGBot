from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from queue_tg_bot.db import delete_poll_request_by_id


RETENTION_DATES_PER_SUBJECT = 3


@dataclass(slots=True, frozen=True)
class CleanupResult:
    deleted_request_ids: list[int]
    deleted_carryover_ids: list[int]
    cleared_snapshot_queue_ids: list[int]


def cleanup_old_data(database_path: Path) -> CleanupResult:
    dates_by_group = _load_dates_by_group(database_path)

    deleted_request_ids: list[int] = []
    deleted_carryover_ids: list[int] = []
    cleared_snapshot_queue_ids = _cleanup_old_queue_snapshots(database_path)
    for (subject, lesson_type), dates in dates_by_group.items():
        if len(dates) <= RETENTION_DATES_PER_SUBJECT:
            continue

        dates_to_delete = dates[RETENTION_DATES_PER_SUBJECT:]
        for lesson_date in dates_to_delete:
            deleted_request_ids.extend(
                _delete_queue_requests_for_date(
                    database_path,
                    subject=subject,
                    lesson_type=lesson_type,
                    lesson_date=lesson_date,
                )
            )
            deleted_carryover_ids.extend(
                _delete_remaining_carryovers_for_date(
                    database_path,
                    subject=subject,
                    lesson_type=lesson_type,
                    source_lesson_date=lesson_date,
                )
            )

    return CleanupResult(
        deleted_request_ids=deleted_request_ids,
        deleted_carryover_ids=deleted_carryover_ids,
        cleared_snapshot_queue_ids=cleared_snapshot_queue_ids,
    )


def _load_dates_by_group(database_path: Path) -> dict[tuple[str, str], list[str]]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT subject, lesson_type, relevant_date
            FROM (
                SELECT subject, lesson_type, lesson_date AS relevant_date
                FROM queues
                UNION
                SELECT subject, lesson_type, source_lesson_date AS relevant_date
                FROM carryovers
            )
            ORDER BY relevant_date DESC
            """
        ).fetchall()

    grouped_dates: dict[tuple[str, str], set[str]] = defaultdict(set)
    for subject, lesson_type, relevant_date in rows:
        grouped_dates[(str(subject), str(lesson_type))].add(str(relevant_date))

    return {
        key: sorted(values, reverse=True)
        for key, values in grouped_dates.items()
    }


def _delete_queue_requests_for_date(
    database_path: Path,
    *,
    subject: str,
    lesson_type: str,
    lesson_date: str,
) -> list[int]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT poll_request_id
            FROM queues
            WHERE subject = ? AND lesson_type = ? AND lesson_date = ?
            ORDER BY poll_request_id
            """,
            (subject, lesson_type, lesson_date),
        ).fetchall()

    deleted_request_ids: list[int] = []
    for row in rows:
        request_id = int(row[0])
        if delete_poll_request_by_id(database_path, request_id=request_id):
            deleted_request_ids.append(request_id)
    return deleted_request_ids


def _delete_remaining_carryovers_for_date(
    database_path: Path,
    *,
    subject: str,
    lesson_type: str,
    source_lesson_date: str,
) -> list[int]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT id
            FROM carryovers
            WHERE subject = ? AND lesson_type = ? AND source_lesson_date = ?
            ORDER BY id
            """,
            (subject, lesson_type, source_lesson_date),
        ).fetchall()
        carryover_ids = [int(row[0]) for row in rows]
        if not carryover_ids:
            return []

        placeholders = ", ".join("?" for _ in carryover_ids)
        connection.execute(
            f"""
            DELETE FROM carryover_entries
            WHERE carryover_id IN ({placeholders})
            """,
            tuple(carryover_ids),
        )
        connection.execute(
            f"""
            DELETE FROM carryovers
            WHERE id IN ({placeholders})
            """,
            tuple(carryover_ids),
        )
        connection.commit()

    return carryover_ids


def _cleanup_old_queue_snapshots(database_path: Path) -> list[int]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT id, subject, lesson_type, lesson_date
            FROM queues
            ORDER BY subject, lesson_type, lesson_date DESC, id DESC
            """
        ).fetchall()

        latest_queue_id_by_group: dict[tuple[str, str], int] = {}
        queue_ids_to_clear: list[int] = []
        for row in rows:
            queue_id = int(row[0])
            group_key = (str(row[1]), str(row[2]))
            if group_key not in latest_queue_id_by_group:
                latest_queue_id_by_group[group_key] = queue_id
                continue
            queue_ids_to_clear.append(queue_id)

        for queue_id in queue_ids_to_clear:
            connection.execute(
                """
                DELETE FROM queue_snapshot_entries
                WHERE queue_id = ?
                """,
                (queue_id,),
            )
            connection.execute(
                """
                DELETE FROM queue_snapshots
                WHERE queue_id = ?
                """,
                (queue_id,),
            )
        connection.commit()

    return queue_ids_to_clear
