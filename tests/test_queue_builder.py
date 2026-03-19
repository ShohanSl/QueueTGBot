from datetime import date

from queue_tg_bot.models import PublishedPollRequest, QueueMember
from queue_tg_bot.queue_builder import format_queue_message


def test_format_queue_message_handles_empty_queue() -> None:
    request = PublishedPollRequest(
        request_id=1,
        subject="АПК",
        lesson_date=date(2026, 3, 19),
        lesson_type="общ",
        poll_id="poll-1",
    )

    formatted = format_queue_message(
        request,
        [],
        [],
        submitter_user_ids=[],
        unknown_user_ids=[],
    )

    assert "Очередь: АПК 19.03 Общее занятие" in formatted
    assert "Никто не выбрал вариант" in formatted


def test_format_queue_message_renders_numbered_members() -> None:
    request = PublishedPollRequest(
        request_id=1,
        subject="АПК",
        lesson_date=date(2026, 3, 19),
        lesson_type="2пг",
        poll_id="poll-1",
    )
    members = [
        QueueMember(user_id=1, last_name="Иванов"),
        QueueMember(user_id=2, last_name="Петров"),
    ]

    formatted = format_queue_message(
        request,
        [],
        members,
        submitter_user_ids=[1, 2],
        unknown_user_ids=[],
    )

    assert "Очередь: АПК 19.03 Вторая подгруппа" in formatted
    assert "1. Иванов" in formatted
    assert "2. Петров" in formatted


def test_format_queue_message_explains_missing_user_mappings() -> None:
    request = PublishedPollRequest(
        request_id=1,
        subject="АПК",
        lesson_date=date(2026, 3, 19),
        lesson_type="общ",
        poll_id="poll-1",
    )

    formatted = format_queue_message(
        request,
        [],
        [],
        submitter_user_ids=[1380220509],
        unknown_user_ids=[1380220509],
    )

    assert "Голоса за вариант «Сдаю» были" in formatted
    assert "1380220509" in formatted


def test_format_queue_message_adds_separator_after_carryovers() -> None:
    request = PublishedPollRequest(
        request_id=1,
        subject="АПК",
        lesson_date=date(2026, 3, 19),
        lesson_type="1пг",
        poll_id="poll-1",
    )
    formatted = format_queue_message(
        request,
        [QueueMember(user_id=1, last_name="Иванов")],
        [QueueMember(user_id=2, last_name="Петров")],
        submitter_user_ids=[1, 2],
        unknown_user_ids=[],
    )

    assert "1. Иванов" in formatted
    assert "---" in formatted
    assert "2. Петров" in formatted


def test_format_queue_message_renders_carryovers_without_new_votes() -> None:
    request = PublishedPollRequest(
        request_id=1,
        subject="АПК",
        lesson_date=date(2026, 3, 19),
        lesson_type="общ",
        poll_id="poll-1",
    )

    formatted = format_queue_message(
        request,
        [QueueMember(user_id=1, last_name="Иванов")],
        [],
        submitter_user_ids=[],
        unknown_user_ids=[],
    )

    assert "Очередь: АПК 19.03 Общее занятие" in formatted
    assert "1. Иванов" in formatted
    assert "---" in formatted
    assert "Никто не выбрал вариант" not in formatted
