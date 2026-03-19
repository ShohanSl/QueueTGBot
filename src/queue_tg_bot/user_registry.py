from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True, frozen=True)
class UserEntry:
    user_id: int
    last_name: str


def parse_import_payload(text: str) -> list[UserEntry]:
    entries: list[UserEntry] = []
    seen_user_ids: set[int] = set()
    seen_last_names: set[str] = set()

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        raise ValueError("Список пользователей пуст. Отправьте хотя бы одну строку в формате: 123456789 Иванов")

    for index, line in enumerate(lines, start=1):
        parts = line.split()
        if len(parts) != 2:
            raise ValueError(
                f"Строка {index} имеет неверный формат. Ожидается: <user_id> <фамилия>"
            )

        user_id_raw, last_name = parts
        if not user_id_raw.isdigit():
            raise ValueError(
                f"Строка {index} содержит некорректный user id: {user_id_raw}. Нужен числовой Telegram user id."
            )

        user_id = int(user_id_raw)
        normalized_last_name = last_name.strip()
        if not normalized_last_name:
            raise ValueError(f"Строка {index} не содержит фамилию.")

        if user_id in seen_user_ids:
            raise ValueError(f"В импорте найден дублирующийся user id: {user_id}")

        lowered_last_name = normalized_last_name.lower()
        if lowered_last_name in seen_last_names:
            raise ValueError(f"В импорте найдена дублирующаяся фамилия: {normalized_last_name}")

        seen_user_ids.add(user_id)
        seen_last_names.add(lowered_last_name)
        entries.append(UserEntry(user_id=user_id, last_name=normalized_last_name))

    return entries


def parse_single_user_args(args: list[str]) -> UserEntry:
    if len(args) != 2:
        raise ValueError("Ожидается ровно два аргумента: <user_id> <фамилия>")

    return parse_import_payload(" ".join(args))[0]


def format_user_entries(entries: list[UserEntry]) -> str:
    if not entries:
        return "Список пользователей пуст."

    lines = ["Текущий список пользователей:"]
    for entry in sorted(entries, key=lambda item: item.last_name.lower()):
        lines.append(f"{entry.user_id} {entry.last_name}")
    return "\n".join(lines)
