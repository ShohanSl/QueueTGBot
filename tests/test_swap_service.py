from datetime import date, datetime

import pytest

from queue_tg_bot.models import QueueEntryRecord, QueueRecord
from queue_tg_bot.swap_service import format_final_queue_message, parse_swap_command


def test_parse_swap_command_accepts_expected_format() -> None:
    parsed = parse_swap_command("/swap АПК 19.03 общ Иванов - Петров")

    assert parsed == ("АПК", "19.03", "общ", "Иванов", "Петров")


def test_parse_swap_command_rejects_invalid_format() -> None:
    with pytest.raises(ValueError, match="Команда /swap должна иметь формат"):
        parse_swap_command("/swap АПК 19.03 общ Иванов Петров")


def test_format_final_queue_message_renders_separator_for_carryover() -> None:
    queue_record = QueueRecord(
        queue_id=1,
        subject="АПК",
        lesson_date=date(2026, 3, 19),
        lesson_type="2пг",
        status="published",
        created_at=datetime.fromisoformat("2026-03-18T20:00:00+03:00"),
    )
    entries = [
        QueueEntryRecord(user_id=1, last_name="Иванов", position=1, is_carryover=True),
        QueueEntryRecord(user_id=2, last_name="Петров", position=2, is_carryover=False),
    ]

    formatted = format_final_queue_message(queue_record, entries)

    assert "Финальная очередь: АПК 19.03 Вторая подгруппа" in formatted
    assert "1. Иванов" in formatted
    assert "---" in formatted
    assert "2. Петров" in formatted
