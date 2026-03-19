from __future__ import annotations

import logging


logger = logging.getLogger(__name__)


class QueueService:
    def __init__(self) -> None:
        logger.debug("QueueService initialized.")

