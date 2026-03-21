from __future__ import annotations

import sqlite3
from datetime import datetime, UTC
from pathlib import Path

from queue_tg_bot.models import (
    CarryoverRecord,
    PendingPollRequest,
    PollRequestRecord,
    PublishedPollRequest,
    QueueRecord,
    QueueEntryRecord,
    QueueMember,
    SwapCommandRecord,
)
from queue_tg_bot.user_registry import UserEntry


SCHEMA = """
CREATE TABLE IF NOT EXISTS admin_sessions (
    user_id INTEGER PRIMARY KEY,
    authorized_at TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    last_name TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bot_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    mode TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS poll_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject TEXT NOT NULL,
    lesson_date TEXT NOT NULL,
    lesson_type TEXT NOT NULL,
    requested_by_user_id INTEGER NOT NULL,
    requested_at TEXT NOT NULL,
    publish_date TEXT NOT NULL,
    status TEXT NOT NULL,
    poll_id TEXT,
    poll_message_id INTEGER,
    published_at TEXT,
    UNIQUE(subject, lesson_date, lesson_type)
);

CREATE TABLE IF NOT EXISTS poll_answers (
    poll_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    option_ids TEXT NOT NULL,
    answered_at TEXT NOT NULL,
    PRIMARY KEY (poll_id, user_id)
);

CREATE TABLE IF NOT EXISTS queues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    poll_request_id INTEGER NOT NULL UNIQUE,
    subject TEXT NOT NULL,
    lesson_date TEXT NOT NULL,
    lesson_type TEXT NOT NULL,
    created_at TEXT NOT NULL,
    message_id INTEGER,
    final_message_id INTEGER,
    finalized_at TEXT,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS queue_entries (
    queue_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    last_name TEXT NOT NULL,
    position INTEGER NOT NULL,
    is_carryover INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (queue_id, user_id),
    UNIQUE (queue_id, position)
);

CREATE TABLE IF NOT EXISTS carryovers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject TEXT NOT NULL,
    lesson_type TEXT NOT NULL,
    source_queue_id INTEGER NOT NULL,
    source_lesson_date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    applied_at TEXT,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS carryover_entries (
    carryover_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    last_name TEXT NOT NULL,
    position INTEGER NOT NULL,
    PRIMARY KEY (carryover_id, user_id),
    UNIQUE (carryover_id, position)
);

CREATE TABLE IF NOT EXISTS swap_commands (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    queue_id INTEGER NOT NULL,
    from_user_id INTEGER NOT NULL,
    raw_text TEXT NOT NULL,
    subject TEXT NOT NULL,
    lesson_date TEXT NOT NULL,
    lesson_type TEXT NOT NULL,
    first_last_name TEXT NOT NULL,
    second_last_name TEXT NOT NULL,
    telegram_update_id INTEGER NOT NULL UNIQUE,
    telegram_message_id INTEGER NOT NULL,
    status TEXT NOT NULL,
    reason TEXT,
    created_at TEXT NOT NULL,
    processed_at TEXT,
    step_number INTEGER
);

CREATE TABLE IF NOT EXISTS queue_snapshots (
    queue_id INTEGER NOT NULL,
    step_number INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    source_swap_command_id INTEGER,
    note TEXT,
    PRIMARY KEY (queue_id, step_number)
);

CREATE TABLE IF NOT EXISTS queue_snapshot_entries (
    queue_id INTEGER NOT NULL,
    step_number INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    last_name TEXT NOT NULL,
    position INTEGER NOT NULL,
    is_carryover INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (queue_id, step_number, user_id),
    UNIQUE (queue_id, step_number, position)
);
"""


def initialize_database(database_path: Path) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(database_path) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.executescript(SCHEMA)
        _apply_migrations(connection)
        connection.commit()


def _apply_migrations(connection: sqlite3.Connection) -> None:
    poll_request_columns = {
        row[1]
        for row in connection.execute("PRAGMA table_info(poll_requests)").fetchall()
    }

    if not poll_request_columns:
        return

    if "poll_id" not in poll_request_columns:
        connection.execute("ALTER TABLE poll_requests ADD COLUMN poll_id TEXT")

    if "poll_message_id" not in poll_request_columns:
        connection.execute("ALTER TABLE poll_requests ADD COLUMN poll_message_id INTEGER")

    if "published_at" not in poll_request_columns:
        connection.execute("ALTER TABLE poll_requests ADD COLUMN published_at TEXT")

    queue_columns = {
        row[1]
        for row in connection.execute("PRAGMA table_info(queues)").fetchall()
    }
    if queue_columns:
        if "final_message_id" not in queue_columns:
            connection.execute("ALTER TABLE queues ADD COLUMN final_message_id INTEGER")
        if "finalized_at" not in queue_columns:
            connection.execute("ALTER TABLE queues ADD COLUMN finalized_at TEXT")


def is_admin_authorized(database_path: Path, user_id: int) -> bool:
    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT is_active
            FROM admin_sessions
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

    return bool(row and row[0])


def authorize_admin(database_path: Path, user_id: int) -> None:
    authorized_at = datetime.now(UTC).isoformat()

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO admin_sessions (user_id, authorized_at, is_active)
            VALUES (?, ?, 1)
            ON CONFLICT(user_id) DO UPDATE SET
                authorized_at = excluded.authorized_at,
                is_active = 1
            """,
            (user_id, authorized_at),
        )
        connection.commit()


def get_last_update_id(database_path: Path) -> int | None:
    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT value
            FROM app_state
            WHERE key = 'last_update_id'
            """
        ).fetchone()

    if row is None:
        return None
    return int(row[0])


def set_last_update_id(database_path: Path, update_id: int) -> None:
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO app_state (key, value)
            VALUES ('last_update_id', ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (str(update_id),),
        )
        connection.commit()


def get_pending_private_action(database_path: Path, user_id: int) -> str | None:
    state_key = f"pending_private_action:{user_id}"

    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT value
            FROM app_state
            WHERE key = ?
            """,
            (state_key,),
        ).fetchone()

    if row is None:
        return None
    return row[0]


def set_pending_private_action(database_path: Path, user_id: int, action: str) -> None:
    state_key = f"pending_private_action:{user_id}"

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO app_state (key, value)
            VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (state_key, action),
        )
        connection.commit()


def clear_pending_private_action(database_path: Path, user_id: int) -> None:
    state_key = f"pending_private_action:{user_id}"

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            DELETE FROM app_state
            WHERE key = ?
            """,
            (state_key,),
        )
        connection.commit()


def replace_users(database_path: Path, entries: list[UserEntry]) -> None:
    created_at = datetime.now(UTC).isoformat()

    with sqlite3.connect(database_path) as connection:
        connection.execute("DELETE FROM users")
        connection.executemany(
            """
            INSERT INTO users (user_id, last_name, created_at)
            VALUES (?, ?, ?)
            """,
            [(entry.user_id, entry.last_name, created_at) for entry in entries],
        )
        connection.commit()


def list_users(database_path: Path) -> list[UserEntry]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT user_id, last_name
            FROM users
            ORDER BY LOWER(last_name), user_id
            """
        ).fetchall()

    return [UserEntry(user_id=row[0], last_name=row[1]) for row in rows]


def list_users_by_last_names(database_path: Path, last_names: list[str]) -> list[UserEntry]:
    if not last_names:
        return []

    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT user_id, last_name
            FROM users
            """,
        ).fetchall()

    requested = {last_name.lower() for last_name in last_names}
    return [
        UserEntry(user_id=int(row[0]), last_name=str(row[1]))
        for row in rows
        if str(row[1]).lower() in requested
    ]


def upsert_user(database_path: Path, entry: UserEntry) -> str:
    created_at = datetime.now(UTC).isoformat()

    with sqlite3.connect(database_path) as connection:
        existing_by_last_name = connection.execute(
            """
            SELECT user_id
            FROM users
            WHERE LOWER(last_name) = LOWER(?)
            """,
            (entry.last_name,),
        ).fetchone()
        if existing_by_last_name and existing_by_last_name[0] != entry.user_id:
            raise ValueError(
                f"Фамилия {entry.last_name} уже привязана к другому user id: {existing_by_last_name[0]}"
            )

        existing_by_user_id = connection.execute(
            """
            SELECT user_id
            FROM users
            WHERE user_id = ?
            """,
            (entry.user_id,),
        ).fetchone()

        if existing_by_user_id:
            connection.execute(
                """
                UPDATE users
                SET last_name = ?
                WHERE user_id = ?
                """,
                (entry.last_name, entry.user_id),
            )
            connection.commit()
            return "updated"

        connection.execute(
            """
            INSERT INTO users (user_id, last_name, created_at)
            VALUES (?, ?, ?)
            """,
            (entry.user_id, entry.last_name, created_at),
        )
        connection.commit()
        return "created"


def delete_user(database_path: Path, user_id: int) -> bool:
    with sqlite3.connect(database_path) as connection:
        cursor = connection.execute(
            """
            DELETE FROM users
            WHERE user_id = ?
            """,
            (user_id,),
        )
        connection.commit()

    return cursor.rowcount > 0


def create_poll_request(
    database_path: Path,
    *,
    subject: str,
    lesson_date: str,
    lesson_type: str,
    requested_by_user_id: int,
    requested_at: str,
    publish_date: str,
) -> None:
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO poll_requests (
                subject,
                lesson_date,
                lesson_type,
                requested_by_user_id,
                requested_at,
                publish_date,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?, 'pending')
            """,
            (
                subject,
                lesson_date,
                lesson_type,
                requested_by_user_id,
                requested_at,
                publish_date,
            ),
        )
        connection.commit()


def get_poll_request_by_key(
    database_path: Path,
    *,
    subject: str,
    lesson_date: str,
    lesson_type: str,
) -> tuple[int, str, str] | None:
    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT id, publish_date, status
            FROM poll_requests
            WHERE subject = ? AND lesson_date = ? AND lesson_type = ?
            """,
            (subject, lesson_date, lesson_type),
        ).fetchone()

    if row is None:
        return None
    return int(row[0]), str(row[1]), str(row[2])


def list_pending_poll_requests_for_publish_date(
    database_path: Path,
    *,
    publish_date: str,
) -> list[PendingPollRequest]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT id, subject, lesson_date, lesson_type, publish_date
            FROM poll_requests
            WHERE publish_date = ? AND status = 'pending'
            ORDER BY lesson_date, subject, lesson_type, id
            """,
            (publish_date,),
        ).fetchall()

    return [
        PendingPollRequest(
            request_id=row[0],
            subject=row[1],
            lesson_date=datetime.fromisoformat(row[2]).date(),
            lesson_type=row[3],
            publish_date=datetime.fromisoformat(row[4]).date(),
        )
        for row in rows
    ]


def mark_poll_request_published(
    database_path: Path,
    *,
    request_id: int,
    poll_id: str,
    poll_message_id: int,
    published_at: str,
) -> None:
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            UPDATE poll_requests
            SET
                status = 'published',
                poll_id = ?,
                poll_message_id = ?,
                published_at = ?
            WHERE id = ?
            """,
            (poll_id, poll_message_id, published_at, request_id),
        )
        connection.commit()


def list_poll_requests(database_path: Path) -> list[PollRequestRecord]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT id, subject, lesson_date, lesson_type, publish_date, status, requested_at
            FROM poll_requests
            ORDER BY publish_date, lesson_date, subject, lesson_type, id
            """
        ).fetchall()

    return [
        PollRequestRecord(
            request_id=row[0],
            subject=row[1],
            lesson_date=datetime.fromisoformat(row[2]).date(),
            lesson_type=row[3],
            publish_date=datetime.fromisoformat(row[4]).date(),
            status=row[5],
            requested_at=datetime.fromisoformat(row[6]),
        )
        for row in rows
    ]


def list_all_carryovers(database_path: Path) -> list[CarryoverRecord]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT id, subject, lesson_type, source_lesson_date, status, created_at
            FROM carryovers
            ORDER BY source_lesson_date DESC, subject, lesson_type, id DESC
            """
        ).fetchall()

    return [
        CarryoverRecord(
            carryover_id=int(row[0]),
            subject=str(row[1]),
            lesson_type=str(row[2]),
            source_lesson_date=datetime.fromisoformat(row[3]).date(),
            status=str(row[4]),
            created_at=datetime.fromisoformat(row[5]),
        )
        for row in rows
    ]


def get_poll_request_by_id(
    database_path: Path,
    *,
    request_id: int,
) -> PollRequestRecord | None:
    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT id, subject, lesson_date, lesson_type, publish_date, status, requested_at
            FROM poll_requests
            WHERE id = ?
            """,
            (request_id,),
        ).fetchone()

    if row is None:
        return None

    return PollRequestRecord(
        request_id=row[0],
        subject=row[1],
        lesson_date=datetime.fromisoformat(row[2]).date(),
        lesson_type=row[3],
        publish_date=datetime.fromisoformat(row[4]).date(),
        status=row[5],
        requested_at=datetime.fromisoformat(row[6]),
    )


def delete_poll_request_by_id(database_path: Path, *, request_id: int) -> bool:
    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT poll_id
            FROM poll_requests
            WHERE id = ?
            """,
            (request_id,),
        ).fetchone()
        if row is None:
            return False

        poll_id = row[0]
        queue_rows = connection.execute(
            """
            SELECT id
            FROM queues
            WHERE poll_request_id = ?
            """,
            (request_id,),
        ).fetchall()
        queue_ids = [int(item[0]) for item in queue_rows]

        carryover_rows = connection.execute(
            """
            SELECT id
            FROM carryovers
            WHERE source_queue_id IN (
                SELECT id
                FROM queues
                WHERE poll_request_id = ?
            )
            """,
            (request_id,),
        ).fetchall()
        carryover_ids = [int(item[0]) for item in carryover_rows]

        if poll_id:
            connection.execute(
                """
                DELETE FROM poll_answers
                WHERE poll_id = ?
                """,
                (poll_id,),
            )

        for queue_id in queue_ids:
            connection.execute(
                """
                DELETE FROM queue_entries
                WHERE queue_id = ?
                """,
                (queue_id,),
            )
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
            connection.execute(
                """
                DELETE FROM swap_commands
                WHERE queue_id = ?
                """,
                (queue_id,),
            )

        for carryover_id in carryover_ids:
            connection.execute(
                """
                DELETE FROM carryover_entries
                WHERE carryover_id = ?
                """,
                (carryover_id,),
            )

        if carryover_ids:
            placeholders = ", ".join("?" for _ in carryover_ids)
            connection.execute(
                f"""
                DELETE FROM carryovers
                WHERE id IN ({placeholders})
                """,
                tuple(carryover_ids),
            )

        connection.execute(
            """
            DELETE FROM queues
            WHERE poll_request_id = ?
            """,
            (request_id,),
        )
        cursor = connection.execute(
            """
            DELETE FROM poll_requests
            WHERE id = ?
            """,
            (request_id,),
        )
        connection.commit()

    return cursor.rowcount > 0


def save_poll_answer(
    database_path: Path,
    *,
    poll_id: str,
    user_id: int,
    option_ids: list[int],
    answered_at: str,
) -> None:
    option_ids_raw = ",".join(str(option_id) for option_id in option_ids)

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO poll_answers (poll_id, user_id, option_ids, answered_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(poll_id, user_id) DO UPDATE SET
                option_ids = excluded.option_ids,
                answered_at = excluded.answered_at
            """,
            (poll_id, user_id, option_ids_raw, answered_at),
        )
        connection.commit()


def list_published_poll_requests_for_publish_date(
    database_path: Path,
    *,
    publish_date: str,
) -> list[PublishedPollRequest]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT id, subject, lesson_date, lesson_type, poll_id
            FROM poll_requests
            WHERE publish_date = ? AND status = 'published' AND poll_id IS NOT NULL
            ORDER BY lesson_date, subject, lesson_type, id
            """,
            (publish_date,),
        ).fetchall()

    return [
        PublishedPollRequest(
            request_id=row[0],
            subject=row[1],
            lesson_date=datetime.fromisoformat(row[2]).date(),
            lesson_type=row[3],
            poll_id=row[4],
        )
        for row in rows
    ]


def list_submitter_user_ids_by_poll_id(database_path: Path, *, poll_id: str) -> list[int]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT user_id, option_ids
            FROM poll_answers
            WHERE poll_id = ?
            ORDER BY answered_at, user_id
            """,
            (poll_id,),
        ).fetchall()

    submitter_user_ids: list[int] = []
    for user_id, option_ids_raw in rows:
        option_ids = {int(item) for item in option_ids_raw.split(",") if item}
        if 0 in option_ids:
            submitter_user_ids.append(int(user_id))
    return submitter_user_ids


def list_queue_members_by_user_ids(database_path: Path, user_ids: list[int]) -> list[QueueMember]:
    if not user_ids:
        return []

    placeholders = ", ".join("?" for _ in user_ids)
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            f"""
            SELECT user_id, last_name
            FROM users
            WHERE user_id IN ({placeholders})
            """,
            tuple(user_ids),
        ).fetchall()

    user_map = {int(row[0]): QueueMember(user_id=int(row[0]), last_name=str(row[1])) for row in rows}
    return [user_map[user_id] for user_id in user_ids if user_id in user_map]


def create_queue_with_entries(
    database_path: Path,
    *,
    poll_request_id: int,
    subject: str,
    lesson_date: str,
    lesson_type: str,
    created_at: str,
    carryover_members: list[QueueMember],
    regular_members: list[QueueMember],
) -> int:
    with sqlite3.connect(database_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO queues (
                poll_request_id,
                subject,
                lesson_date,
                lesson_type,
                created_at,
                status
            )
            VALUES (?, ?, ?, ?, ?, 'published')
            """,
            (poll_request_id, subject, lesson_date, lesson_type, created_at),
        )
        queue_id = int(cursor.lastrowid)
        ordered_members: list[tuple[QueueMember, int]] = [
            (member, 1) for member in carryover_members
        ] + [
            (member, 0) for member in regular_members
        ]
        connection.executemany(
            """
            INSERT INTO queue_entries (queue_id, user_id, last_name, position, is_carryover)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (queue_id, member.user_id, member.last_name, index, is_carryover)
                for index, (member, is_carryover) in enumerate(ordered_members, start=1)
            ],
        )
        _insert_queue_snapshot(
            connection,
            queue_id=queue_id,
            step_number=0,
            created_at=created_at,
            source_swap_command_id=None,
            note="initial",
            entries=[
                (
                    member.user_id,
                    member.last_name,
                    index,
                    is_carryover,
                )
                for index, (member, is_carryover) in enumerate(ordered_members, start=1)
            ],
        )
        connection.commit()
    return queue_id


def set_queue_message_id(database_path: Path, *, queue_id: int, message_id: int) -> None:
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            UPDATE queues
            SET message_id = ?
            WHERE id = ?
            """,
            (message_id, queue_id),
        )
        connection.commit()


def set_queue_final_message(
    database_path: Path,
    *,
    queue_id: int,
    final_message_id: int,
    finalized_at: str,
) -> None:
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            UPDATE queues
            SET final_message_id = ?, finalized_at = ?, status = 'finalized'
            WHERE id = ?
            """,
            (final_message_id, finalized_at, queue_id),
        )
        connection.commit()


def mark_poll_request_queue_built(database_path: Path, *, request_id: int) -> None:
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            UPDATE poll_requests
            SET status = 'queue_built'
            WHERE id = ?
            """,
            (request_id,),
        )
        connection.commit()


def get_queue_id_by_request_params(
    database_path: Path,
    *,
    subject: str,
    lesson_date: str,
    lesson_type: str,
) -> int | None:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT id, subject, lesson_type
            FROM queues
            WHERE lesson_date = ?
            ORDER BY id DESC
            """,
            (lesson_date,),
        ).fetchall()

    normalized_subject = subject.lower()
    normalized_lesson_type = lesson_type.lower()
    for row in rows:
        if str(row[1]).lower() == normalized_subject and str(row[2]).lower() == normalized_lesson_type:
            return int(row[0])
    return None


def get_queue_by_lesson_params(
    database_path: Path,
    *,
    subject: str,
    lesson_date: str,
    lesson_type: str,
) -> QueueRecord | None:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT id, subject, lesson_date, lesson_type, status, created_at, finalized_at
            FROM queues
            WHERE lesson_date = ?
            ORDER BY id DESC
            """,
            (lesson_date,),
        ).fetchall()

    normalized_subject = subject.lower()
    normalized_lesson_type = lesson_type.lower()
    for row in rows:
        if str(row[1]).lower() == normalized_subject and str(row[3]).lower() == normalized_lesson_type:
            return QueueRecord(
                queue_id=int(row[0]),
                subject=str(row[1]),
                lesson_date=datetime.fromisoformat(row[2]).date(),
                lesson_type=str(row[3]),
                status=str(row[4]),
                created_at=datetime.fromisoformat(row[5]),
                finalized_at=datetime.fromisoformat(row[6]) if row[6] is not None else None,
            )
    return None


def list_queues_for_lesson_date(database_path: Path, *, lesson_date: str) -> list[QueueRecord]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT id, subject, lesson_date, lesson_type, status, created_at, finalized_at
            FROM queues
            WHERE lesson_date = ?
            ORDER BY subject, lesson_type, id
            """,
            (lesson_date,),
        ).fetchall()

    return [
        QueueRecord(
            queue_id=int(row[0]),
            subject=str(row[1]),
            lesson_date=datetime.fromisoformat(row[2]).date(),
            lesson_type=str(row[3]),
            status=str(row[4]),
            created_at=datetime.fromisoformat(row[5]),
            finalized_at=datetime.fromisoformat(row[6]) if row[6] is not None else None,
        )
        for row in rows
    ]


def list_all_queues(database_path: Path) -> list[QueueRecord]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT id, subject, lesson_date, lesson_type, status, created_at, finalized_at
            FROM queues
            ORDER BY lesson_date DESC, subject, lesson_type, id DESC
            """
        ).fetchall()

    return [
        QueueRecord(
            queue_id=int(row[0]),
            subject=str(row[1]),
            lesson_date=datetime.fromisoformat(row[2]).date(),
            lesson_type=str(row[3]),
            status=str(row[4]),
            created_at=datetime.fromisoformat(row[5]),
            finalized_at=datetime.fromisoformat(row[6]) if row[6] is not None else None,
        )
        for row in rows
    ]


def list_queue_entries(database_path: Path, *, queue_id: int) -> list[QueueEntryRecord]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT user_id, last_name, position, is_carryover
            FROM queue_entries
            WHERE queue_id = ?
            ORDER BY position
            """,
            (queue_id,),
        ).fetchall()

    return [
        QueueEntryRecord(
            user_id=int(row[0]),
            last_name=str(row[1]),
            position=int(row[2]),
            is_carryover=bool(row[3]),
        )
        for row in rows
    ]


def list_queue_snapshot_entries(
    database_path: Path,
    *,
    queue_id: int,
    step_number: int,
) -> list[QueueEntryRecord]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT user_id, last_name, position, is_carryover
            FROM queue_snapshot_entries
            WHERE queue_id = ? AND step_number = ?
            ORDER BY position
            """,
            (queue_id, step_number),
        ).fetchall()

    return [
        QueueEntryRecord(
            user_id=int(row[0]),
            last_name=str(row[1]),
            position=int(row[2]),
            is_carryover=bool(row[3]),
        )
        for row in rows
    ]


def replace_queue_entries(
    database_path: Path,
    *,
    queue_id: int,
    entries: list[QueueEntryRecord],
) -> None:
    with sqlite3.connect(database_path) as connection:
        connection.execute("DELETE FROM queue_entries WHERE queue_id = ?", (queue_id,))
        connection.executemany(
            """
            INSERT INTO queue_entries (queue_id, user_id, last_name, position, is_carryover)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    queue_id,
                    entry.user_id,
                    entry.last_name,
                    entry.position,
                    int(entry.is_carryover),
                )
                for entry in entries
            ],
        )
        connection.commit()


def get_max_applied_swap_step(database_path: Path, *, queue_id: int) -> int:
    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT COALESCE(MAX(step_number), 0)
            FROM swap_commands
            WHERE queue_id = ? AND status = 'applied'
            """,
            (queue_id,),
        ).fetchone()

    return int(row[0])


def supersede_pending_carryovers(database_path: Path, *, subject: str, lesson_type: str) -> None:
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            UPDATE carryovers
            SET status = 'superseded'
            WHERE subject = ? AND lesson_type = ? AND status = 'pending'
            """,
            (subject, lesson_type),
        )
        connection.commit()


def create_carryover(
    database_path: Path,
    *,
    subject: str,
    lesson_type: str,
    source_queue_id: int,
    source_lesson_date: str,
    created_at: str,
    members: list[QueueMember],
) -> int:
    with sqlite3.connect(database_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO carryovers (
                subject,
                lesson_type,
                source_queue_id,
                source_lesson_date,
                created_at,
                status
            )
            VALUES (?, ?, ?, ?, ?, 'pending')
            """,
            (subject, lesson_type, source_queue_id, source_lesson_date, created_at),
        )
        carryover_id = int(cursor.lastrowid)
        connection.executemany(
            """
            INSERT INTO carryover_entries (carryover_id, user_id, last_name, position)
            VALUES (?, ?, ?, ?)
            """,
            [
                (carryover_id, member.user_id, member.last_name, index)
                for index, member in enumerate(members, start=1)
            ],
        )
        connection.commit()
    return carryover_id


def get_pending_carryover(database_path: Path, *, subject: str, lesson_type: str) -> CarryoverRecord | None:
    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT id, subject, lesson_type, source_lesson_date, status, created_at
            FROM carryovers
            WHERE subject = ? AND lesson_type = ? AND status = 'pending'
            ORDER BY id DESC
            LIMIT 1
            """,
            (subject, lesson_type),
        ).fetchone()

    if row is None:
        return None

    return CarryoverRecord(
        carryover_id=int(row[0]),
        subject=str(row[1]),
        lesson_type=str(row[2]),
        source_lesson_date=datetime.fromisoformat(row[3]).date(),
        status=str(row[4]),
        created_at=datetime.fromisoformat(row[5]),
    )


def list_carryover_members(database_path: Path, *, carryover_id: int) -> list[QueueMember]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT user_id, last_name
            FROM carryover_entries
            WHERE carryover_id = ?
            ORDER BY position
            """,
            (carryover_id,),
        ).fetchall()

    return [QueueMember(user_id=int(row[0]), last_name=str(row[1])) for row in rows]


def mark_carryover_applied(database_path: Path, *, carryover_id: int, applied_at: str) -> None:
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            UPDATE carryovers
            SET status = 'applied', applied_at = ?
            WHERE id = ?
            """,
            (applied_at, carryover_id),
        )
        connection.commit()


def get_next_queue_snapshot_step(database_path: Path, *, queue_id: int) -> int:
    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT COALESCE(MAX(step_number), -1) + 1
            FROM queue_snapshots
            WHERE queue_id = ?
            """,
            (queue_id,),
        ).fetchone()

    return int(row[0])


def create_queue_snapshot(
    database_path: Path,
    *,
    queue_id: int,
    step_number: int,
    created_at: str,
    source_swap_command_id: int | None,
    note: str,
    entries: list[QueueEntryRecord],
) -> None:
    with sqlite3.connect(database_path) as connection:
        _insert_queue_snapshot(
            connection,
            queue_id=queue_id,
            step_number=step_number,
            created_at=created_at,
            source_swap_command_id=source_swap_command_id,
            note=note,
            entries=[
                (
                    entry.user_id,
                    entry.last_name,
                    entry.position,
                    int(entry.is_carryover),
                )
                for entry in entries
            ],
        )
        connection.commit()


def create_swap_command(
    database_path: Path,
    *,
    queue_id: int,
    from_user_id: int,
    raw_text: str,
    subject: str,
    lesson_date: str,
    lesson_type: str,
    first_last_name: str,
    second_last_name: str,
    telegram_update_id: int,
    telegram_message_id: int,
    status: str,
    reason: str | None,
    created_at: str,
    processed_at: str | None,
    step_number: int | None,
) -> int:
    with sqlite3.connect(database_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO swap_commands (
                queue_id,
                from_user_id,
                raw_text,
                subject,
                lesson_date,
                lesson_type,
                first_last_name,
                second_last_name,
                telegram_update_id,
                telegram_message_id,
                status,
                reason,
                created_at,
                processed_at,
                step_number
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                queue_id,
                from_user_id,
                raw_text,
                subject,
                lesson_date,
                lesson_type,
                first_last_name,
                second_last_name,
                telegram_update_id,
                telegram_message_id,
                status,
                reason,
                created_at,
                processed_at,
                step_number,
            ),
        )
        connection.commit()
    return int(cursor.lastrowid)


def has_swap_command_for_update(database_path: Path, *, telegram_update_id: int) -> bool:
    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT 1
            FROM swap_commands
            WHERE telegram_update_id = ?
            """,
            (telegram_update_id,),
        ).fetchone()

    return row is not None


def _insert_queue_snapshot(
    connection: sqlite3.Connection,
    *,
    queue_id: int,
    step_number: int,
    created_at: str,
    source_swap_command_id: int | None,
    note: str,
    entries: list[tuple[int, str, int, int]],
) -> None:
    connection.execute(
        """
        INSERT INTO queue_snapshots (queue_id, step_number, created_at, source_swap_command_id, note)
        VALUES (?, ?, ?, ?, ?)
        """,
        (queue_id, step_number, created_at, source_swap_command_id, note),
    )
    connection.executemany(
        """
        INSERT INTO queue_snapshot_entries (
            queue_id,
            step_number,
            user_id,
            last_name,
            position,
            is_carryover
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            (queue_id, step_number, user_id, last_name, position, is_carryover)
            for user_id, last_name, position, is_carryover in entries
        ],
    )
