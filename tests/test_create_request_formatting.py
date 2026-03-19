from datetime import date, datetime

from queue_tg_bot.create_request_service import format_poll_request_list
from queue_tg_bot.models import PollRequestRecord


def test_format_poll_request_list_handles_empty_records() -> None:
    assert format_poll_request_list([]) == "Заявок на публикацию опросов пока нет."


def test_format_poll_request_list_formats_records() -> None:
    records = [
        PollRequestRecord(
            request_id=1,
            subject="АПК",
            lesson_date=date(2026, 3, 19),
            lesson_type="общ",
            publish_date=date(2026, 3, 18),
            status="pending",
            requested_at=datetime.fromisoformat("2026-03-17T11:45:00+03:00"),
        )
    ]

    formatted = format_poll_request_list(records)

    assert "[1] АПК 19.03 общ | публикация: 18.03 | создано: 17.03 11:45 | статус: pending" in formatted
