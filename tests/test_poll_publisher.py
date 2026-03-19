from datetime import date

from queue_tg_bot.models import PendingPollRequest
from queue_tg_bot.poll_publisher import build_poll_question


def test_build_poll_question_formats_text() -> None:
    request = PendingPollRequest(
        request_id=1,
        subject="АПК",
        lesson_date=date(2026, 3, 18),
        lesson_type="2пг",
        publish_date=date(2026, 3, 17),
    )

    assert build_poll_question(request) == "АПК 18.03 Вторая подгруппа"
