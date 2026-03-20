from __future__ import annotations

import os
from datetime import datetime, time
from pathlib import Path

from dotenv import load_dotenv

from queue_tg_bot.models import AppConfig, ScheduleConfig, TimeWindow


def load_config() -> AppConfig:
    load_dotenv()

    bot_token = _get_required("BOT_TOKEN")
    admin_password = _get_required("ADMIN_PASSWORD")
    group_chat_id = int(_get_required("GROUP_CHAT_ID"))
    group_message_thread_id = _get_optional_int("GROUP_MESSAGE_THREAD_ID")
    database_path = Path(_get_required("DATABASE_PATH"))
    log_dir = Path(_get_required("LOG_DIR"))
    sleep_enabled = _get_bool("SLEEP_ENABLED", default=False)
    timezone_name = os.getenv("TIMEZONE", "Europe/Minsk")

    schedule = ScheduleConfig(
        create_window=TimeWindow(
            start=_parse_time(_get_required("CREATE_WINDOW_START")),
            end=_parse_time(_get_required("CREATE_WINDOW_END")),
        ),
        build_queue_window=TimeWindow(
            start=_parse_time(_get_required("BUILD_QUEUE_WINDOW_START")),
            end=_parse_time(_get_required("BUILD_QUEUE_WINDOW_END")),
        ),
        finalize_window=TimeWindow(
            start=_parse_time(_get_required("FINALIZE_WINDOW_START")),
            end=_parse_time(_get_required("FINALIZE_WINDOW_END")),
        ),
    )

    return AppConfig(
        bot_token=bot_token,
        admin_password=admin_password,
        group_chat_id=group_chat_id,
        group_message_thread_id=group_message_thread_id,
        database_path=database_path,
        log_dir=log_dir,
        sleep_enabled=sleep_enabled,
        timezone_name=timezone_name,
        schedule=schedule,
    )


def _get_required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Environment variable {name} is required.")
    return value


def _get_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _get_optional_int(name: str) -> int | None:
    value = os.getenv(name)
    if value is None:
        return None

    stripped = value.strip()
    if stripped == "":
        return None

    try:
        return int(stripped)
    except ValueError as error:
        raise ValueError(f"Environment variable {name} must be an integer.") from error


def _parse_time(value: str) -> time:
    try:
        return datetime.strptime(value, "%H:%M").time()
    except ValueError as error:
        raise ValueError(f"Invalid time value: {value}. Expected HH:MM.") from error
