from __future__ import annotations

import logging


logger = logging.getLogger(__name__)


def finalize_run(sleep_enabled: bool) -> None:
    if sleep_enabled:
        logger.info("Sleep mode is enabled, but system suspend is not implemented yet.")
        return

    logger.info("Sleep mode is disabled. Application will exit normally.")

