from __future__ import annotations

import logging
import os
import subprocess
import shutil


logger = logging.getLogger(__name__)


_ALLOWED_SLEEP_TARGETS = {"suspend", "hibernate", "hybrid-sleep"}


def _sleep_target_from_env() -> str:
    raw = os.getenv("SLEEP_TARGET", "suspend").strip().lower()
    if raw in _ALLOWED_SLEEP_TARGETS:
        return raw
    if raw != "":
        logger.warning(
            "Unknown SLEEP_TARGET=%r. Allowed=%s. Falling back to 'suspend'.",
            raw,
            sorted(_ALLOWED_SLEEP_TARGETS),
        )
    return "suspend"


def _attempt_system_sleep(sleep_target: str) -> None:
    systemctl = shutil.which("systemctl")
    if not systemctl:
        logger.error("systemctl not found in PATH. Cannot sleep the system.")
        return

    cmd = ["sudo", systemctl, sleep_target] if os.geteuid() != 0 else [systemctl, sleep_target]

    logger.info("Requesting system sleep: %s", cmd)
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        logger.info(
            "systemctl %s finished. returncode=%s stdout=%r stderr=%r",
            sleep_target,
            completed.returncode,
            completed.stdout,
            completed.stderr,
        )
    except subprocess.TimeoutExpired:
        # On success the OS will suspend before we can get the result; on failure
        # it may hang due to permissions/policy. Either way, we don't want to block the bot.
        logger.warning(
            "systemctl %s did not finish within timeout; assuming suspend is in progress.",
            sleep_target,
        )
    except Exception:
        logger.exception("Failed to request system sleep via systemctl %s", sleep_target)


def finalize_run(sleep_enabled: bool) -> None:
    if not sleep_enabled:
        logger.info("Sleep mode is disabled. Application will exit normally.")
        return

    sleep_target = _sleep_target_from_env()
    _attempt_system_sleep(sleep_target)

