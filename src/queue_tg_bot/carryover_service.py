from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from queue_tg_bot.db import (
    create_carryover,
    get_queue_id_by_request_params,
    get_pending_carryover,
    list_queue_entries,
    list_carryover_members,
    list_users_by_last_names,
    supersede_pending_carryovers,
)
from queue_tg_bot.models import QueueMember


@dataclass(slots=True, frozen=True)
class CarryoverCreationResult:
    carryover_id: int
    members: list[QueueMember]
    replaced_members: list[QueueMember]


def create_carryover_from_queue(
    *,
    database_path,
    subject: str,
    lesson_date: str,
    lesson_type: str,
    last_passed_last_name: str,
    timezone_name: str,
) -> CarryoverCreationResult:
    queue_id = get_queue_id_by_request_params(
        database_path,
        subject=subject,
        lesson_date=lesson_date,
        lesson_type=lesson_type,
    )
    if queue_id is None:
        raise ValueError("Очередь с такими параметрами не найдена.")

    entries = list_queue_entries(database_path, queue_id=queue_id)
    if not entries:
        raise ValueError("Найденная очередь пуста.")

    normalized_last_name = last_passed_last_name.strip().lower()
    last_passed_index = None
    for index, entry in enumerate(entries):
        if entry.last_name.lower() == normalized_last_name:
            last_passed_index = index
            break

    if last_passed_index is None:
        raise ValueError(f"Фамилия {last_passed_last_name} не найдена в очереди.")

    remaining_entries = entries[last_passed_index + 1 :]
    if not remaining_entries:
        raise ValueError("После указанного пользователя в очереди никого нет. Перенос не требуется.")

    members = [QueueMember(user_id=entry.user_id, last_name=entry.last_name) for entry in remaining_entries]
    previous_carryover = get_pending_carryover(
        database_path,
        subject=subject,
        lesson_type=lesson_type,
    )
    replaced_members = (
        list_carryover_members(database_path, carryover_id=previous_carryover.carryover_id)
        if previous_carryover is not None
        else []
    )

    supersede_pending_carryovers(
        database_path,
        subject=subject,
        lesson_type=lesson_type,
    )
    now = datetime.now(ZoneInfo(timezone_name)).isoformat()
    carryover_id = create_carryover(
        database_path,
        subject=subject,
        lesson_type=lesson_type,
        source_queue_id=queue_id,
        source_lesson_date=lesson_date,
        created_at=now,
        members=members,
    )
    return CarryoverCreationResult(
        carryover_id=carryover_id,
        members=members,
        replaced_members=replaced_members,
    )


def create_manual_carryover(
    *,
    database_path,
    subject: str,
    lesson_type: str,
    last_names: list[str],
    timezone_name: str,
) -> CarryoverCreationResult:
    if not last_names:
        raise ValueError("Нужно указать хотя бы одну фамилию для переноса.")

    normalized_last_names = [last_name.strip() for last_name in last_names if last_name.strip()]
    if not normalized_last_names:
        raise ValueError("Нужно указать хотя бы одну фамилию для переноса.")

    lowered = [last_name.lower() for last_name in normalized_last_names]
    if len(lowered) != len(set(lowered)):
        raise ValueError("В списке ручного переноса есть повторяющиеся фамилии.")

    users = list_users_by_last_names(database_path, normalized_last_names)
    user_map = {user.last_name.lower(): QueueMember(user_id=user.user_id, last_name=user.last_name) for user in users}
    missing_last_names = [last_name for last_name in normalized_last_names if last_name.lower() not in user_map]
    if missing_last_names:
        raise ValueError(
            "Следующие фамилии отсутствуют в справочнике пользователей: "
            + ", ".join(missing_last_names)
        )

    members = [user_map[last_name.lower()] for last_name in normalized_last_names]
    previous_carryover = get_pending_carryover(
        database_path,
        subject=subject,
        lesson_type=lesson_type,
    )
    replaced_members = (
        list_carryover_members(database_path, carryover_id=previous_carryover.carryover_id)
        if previous_carryover is not None
        else []
    )

    supersede_pending_carryovers(
        database_path,
        subject=subject,
        lesson_type=lesson_type,
    )
    now = datetime.now(ZoneInfo(timezone_name)).isoformat()
    carryover_id = create_carryover(
        database_path,
        subject=subject,
        lesson_type=lesson_type,
        source_queue_id=0,
        source_lesson_date=now[:10],
        created_at=now,
        members=members,
    )
    return CarryoverCreationResult(
        carryover_id=carryover_id,
        members=members,
        replaced_members=replaced_members,
    )
