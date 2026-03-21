from datetime import datetime, time

import pytest

from queue_tg_bot.create_request_service import parse_create_command
from queue_tg_bot.models import ScheduleConfig, TimeWindow


def _build_schedule() -> ScheduleConfig:
    return ScheduleConfig(
        create_window=TimeWindow(start=time(12, 0), end=time(13, 0)),
        build_queue_window=TimeWindow(start=time(20, 0), end=time(21, 0)),
        finalize_window=TimeWindow(start=time(8, 0), end=time(8, 20)),
    )


def test_create_command_accepts_future_request_before_old_deadline() -> None:
    now = datetime.fromisoformat("2026-03-17T11:30:00+03:00")

    parsed = parse_create_command(
        ["АПК", "18.03", "2пг"],
        now=now,
        schedule=_build_schedule(),
    )

    assert parsed.subject == "АПК"
    assert parsed.lesson_type == "2пг"
    assert parsed.lesson_date.isoformat() == "2026-03-18"
    assert parsed.publish_date.isoformat() == "2026-03-17"


def test_create_command_accepts_future_request_after_old_deadline() -> None:
    now = datetime.fromisoformat("2026-03-17T15:00:00+03:00")

    parsed = parse_create_command(
        ["АПК", "18.03", "2пг"],
        now=now,
        schedule=_build_schedule(),
    )

    assert parsed.lesson_date.isoformat() == "2026-03-18"
    assert parsed.publish_date.isoformat() == "2026-03-17"


def test_create_command_rejects_invalid_lesson_type() -> None:
    now = datetime.fromisoformat("2026-03-15T10:00:00+03:00")

    with pytest.raises(ValueError, match="Тип занятия"):
        parse_create_command(
            ["АПК", "18.03", "лаб"],
            now=now,
            schedule=_build_schedule(),
        )


def test_create_command_rejects_invalid_date() -> None:
    now = datetime.fromisoformat("2026-03-15T10:00:00+03:00")

    with pytest.raises(ValueError, match="неверный формат"):
        parse_create_command(
            ["АПК", "31.02", "общ"],
            now=now,
            schedule=_build_schedule(),
        )


def test_create_command_accepts_same_day_requests() -> None:
    now = datetime.fromisoformat("2026-03-19T15:00:00+03:00")

    parsed = parse_create_command(
        ["АПК", "19.03", "общ"],
        now=now,
        schedule=_build_schedule(),
    )

    assert parsed.lesson_date.isoformat() == "2026-03-19"
    assert parsed.publish_date.isoformat() == "2026-03-19"


def test_create_command_rejects_past_dates() -> None:
    now = datetime.fromisoformat("2026-03-19T10:00:00+03:00")

    with pytest.raises(ValueError, match="текущую дату и более поздние"):
        parse_create_command(
            ["АПК", "18.03", "общ"],
            now=now,
            schedule=_build_schedule(),
        )
