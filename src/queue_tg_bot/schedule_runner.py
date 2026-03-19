from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from zoneinfo import ZoneInfo

from queue_tg_bot.models import ScheduleConfig


class RunMode(StrEnum):
    CREATE_POLLS = "create_polls"
    BUILD_QUEUES = "build_queues"
    FINALIZE_QUEUES = "finalize_queues"
    IDLE = "idle"


def detect_run_mode(schedule: ScheduleConfig, timezone_name: str) -> RunMode:
    now = datetime.now(ZoneInfo(timezone_name)).time()

    if schedule.create_window.contains(now):
        return RunMode.CREATE_POLLS
    if schedule.build_queue_window.contains(now):
        return RunMode.BUILD_QUEUES
    if schedule.finalize_window.contains(now):
        return RunMode.FINALIZE_QUEUES
    return RunMode.IDLE

