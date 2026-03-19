from datetime import time

from queue_tg_bot.models import ScheduleConfig, TimeWindow
from queue_tg_bot.schedule_runner import RunMode


def test_run_mode_enum_values_are_stable() -> None:
    assert RunMode.CREATE_POLLS == "create_polls"
    assert RunMode.BUILD_QUEUES == "build_queues"
    assert RunMode.FINALIZE_QUEUES == "finalize_queues"
    assert RunMode.IDLE == "idle"


def test_time_window_contains_inclusive_bounds() -> None:
    window = TimeWindow(start=time(12, 0), end=time(13, 0))

    assert window.contains(time(12, 0)) is True
    assert window.contains(time(12, 30)) is True
    assert window.contains(time(13, 0)) is True
    assert window.contains(time(13, 1)) is False


def test_schedule_config_creation() -> None:
    schedule = ScheduleConfig(
        create_window=TimeWindow(start=time(12, 0), end=time(13, 0)),
        build_queue_window=TimeWindow(start=time(20, 0), end=time(21, 0)),
        finalize_window=TimeWindow(start=time(8, 0), end=time(8, 20)),
    )

    assert schedule.create_window.start == time(12, 0)
    assert schedule.build_queue_window.end == time(21, 0)
    assert schedule.finalize_window.end == time(8, 20)
