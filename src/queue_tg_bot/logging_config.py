from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path


class _TelegramTokenRedactionFilter(logging.Filter):
    _TOKEN_PATTERN = re.compile(r"bot\d{6,}:[^/\s\"]+")

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted_message = self._TOKEN_PATTERN.sub("bot<redacted>", message)
        if redacted_message == message:
            return True

        record.msg = redacted_message
        record.args = ()
        return True


def configure_logging(log_dir: Path) -> Path:
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{datetime.now().date().isoformat()}.log"
    redaction_filter = _TelegramTokenRedactionFilter()
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    stream_handler = logging.StreamHandler()
    file_handler.addFilter(redaction_filter)
    stream_handler.addFilter(redaction_filter)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        handlers=[file_handler, stream_handler],
        force=True,
    )

    return log_path
