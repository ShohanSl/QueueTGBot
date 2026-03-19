from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from queue_tg_bot.models import PollRequestRecord, ScheduleConfig


VALID_LESSON_TYPES = {"общ", "1пг", "2пг"}


@dataclass(slots=True, frozen=True)
class CreateRequestCommand:
    subject: str
    lesson_date: date
    lesson_type: str
    publish_date: date


def parse_create_command(
    args: list[str],
    *,
    now: datetime,
    schedule: ScheduleConfig,
) -> CreateRequestCommand:
    if len(args) != 3:
        raise ValueError(
            "Команда /create должна иметь формат: /create <предмет> <дата> <тип>"
        )

    subject, lesson_date_raw, lesson_type = args

    if " " in subject.strip():
        raise ValueError("Название предмета должно быть однословным.")

    if lesson_type not in VALID_LESSON_TYPES:
        raise ValueError("Тип занятия должен быть одним из: общ, 1пг, 2пг.")

    lesson_date = _parse_lesson_date(lesson_date_raw, now)
    if lesson_date <= now.date():
        raise ValueError(
            "Команда на создание опроса подана слишком поздно. "
            f"Для даты {lesson_date:%d.%m} запрос нужно отправить не позже "
            f"{(lesson_date - timedelta(days=1)):%d.%m} {schedule.create_window.start:%H:%M}."
        )

    publish_date = lesson_date - timedelta(days=1)
    deadline = datetime.combine(
        publish_date,
        schedule.create_window.start,
        tzinfo=now.tzinfo,
    )
    if now > deadline:
        raise ValueError(
            "Команда на создание опроса подана слишком поздно. "
            f"Для даты {lesson_date:%d.%m} запрос нужно отправить не позже "
            f"{publish_date:%d.%m} {schedule.create_window.start:%H:%M}."
        )

    return CreateRequestCommand(
        subject=subject,
        lesson_date=lesson_date,
        lesson_type=lesson_type,
        publish_date=publish_date,
    )


def get_current_time(timezone_name: str) -> datetime:
    return datetime.now(ZoneInfo(timezone_name))


def format_create_request_confirmation(command: CreateRequestCommand) -> str:
    return (
        "Заявка на создание опроса сохранена.\n"
        f"Предмет: {command.subject}\n"
        f"Дата занятия: {command.lesson_date:%d.%m}\n"
        f"Тип: {command.lesson_type}\n"
        f"Плановая дата публикации опроса: {command.publish_date:%d.%m}"
    )


def format_poll_request_list(records: list[PollRequestRecord]) -> str:
    if not records:
        return "Заявок на публикацию опросов пока нет."

    lines = ["Текущие заявки на публикацию опросов:"]
    for record in records:
        lines.append(
            (
                f"[{record.request_id}] {record.subject} {record.lesson_date:%d.%m} "
                f"{record.lesson_type} | публикация: {record.publish_date:%d.%m} | "
                f"создано: {record.requested_at:%d.%m %H:%M} | статус: {record.status}"
            )
        )
    return "\n".join(lines)


def _parse_lesson_date(raw_value: str, now: datetime) -> date:
    try:
        day_raw, month_raw = raw_value.split(".")
        lesson_date = date(year=now.year, month=int(month_raw), day=int(day_raw))
    except (ValueError, TypeError) as error:
        raise ValueError(
            f"Дата {raw_value!r} имеет неверный формат. Ожидается дд.мм, например 18.03."
        ) from error

    return lesson_date
