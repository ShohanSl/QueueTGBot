from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path


@dataclass(slots=True, frozen=True)
class TimeWindow:
    start: time
    end: time

    def contains(self, value: time) -> bool:
        return self.start <= value <= self.end


@dataclass(slots=True, frozen=True)
class ScheduleConfig:
    create_window: TimeWindow
    build_queue_window: TimeWindow
    finalize_window: TimeWindow


@dataclass(slots=True, frozen=True)
class AppConfig:
    bot_token: str
    admin_password: str
    group_chat_id: int
    group_message_thread_id: int | None
    database_path: Path
    log_dir: Path
    sleep_enabled: bool
    timezone_name: str
    schedule: ScheduleConfig


@dataclass(slots=True, frozen=True)
class PendingPollRequest:
    request_id: int
    subject: str
    lesson_date: date
    lesson_type: str
    publish_date: date


@dataclass(slots=True, frozen=True)
class PollRequestRecord:
    request_id: int
    subject: str
    lesson_date: date
    lesson_type: str
    publish_date: date
    status: str
    requested_at: datetime


@dataclass(slots=True, frozen=True)
class PublishedPollRequest:
    request_id: int
    subject: str
    lesson_date: date
    lesson_type: str
    poll_id: str


@dataclass(slots=True, frozen=True)
class QueueMember:
    user_id: int
    last_name: str


@dataclass(slots=True, frozen=True)
class CarryoverRecord:
    carryover_id: int
    subject: str
    lesson_type: str
    source_lesson_date: date
    status: str
    created_at: datetime


@dataclass(slots=True, frozen=True)
class QueueEntryRecord:
    user_id: int
    last_name: str
    position: int
    is_carryover: bool


@dataclass(slots=True, frozen=True)
class QueueRecord:
    queue_id: int
    subject: str
    lesson_date: date
    lesson_type: str
    status: str
    created_at: datetime
    finalized_at: datetime | None = None


@dataclass(slots=True, frozen=True)
class SwapCommandRecord:
    command_id: int
    queue_id: int
    from_user_id: int
    raw_text: str
    status: str
    reason: str | None
