from __future__ import annotations

import logging

from queue_tg_bot.logging_config import _TelegramTokenRedactionFilter


def test_telegram_token_redaction_filter_masks_token_in_message() -> None:
    record = logging.LogRecord(
        name="httpx",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='HTTP Request: POST https://api.telegram.org/bot123456:secret_token-value/sendMessage "HTTP/1.1 200 OK"',
        args=(),
        exc_info=None,
    )

    filtered = _TelegramTokenRedactionFilter().filter(record)

    assert filtered is True
    assert "bot<redacted>" in record.msg
    assert "secret_token-value" not in record.msg
