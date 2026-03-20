from __future__ import annotations

from datetime import time
from pathlib import Path
from types import SimpleNamespace

from telegram import Chat, Message, Update, User

from queue_tg_bot.db import get_last_update_id, initialize_database
from queue_tg_bot.main import process_updates
from queue_tg_bot.models import ScheduleConfig, TimeWindow


class FailingTelegramClient:
    def send_message_sync(
        self,
        chat_id: int,
        text: str,
        *,
        message_thread_id: int | None = None,
    ) -> SimpleNamespace:
        raise TimeoutError("send failed")


def _schedule() -> ScheduleConfig:
    return ScheduleConfig(
        create_window=TimeWindow(start=time(12, 0), end=time(13, 0)),
        build_queue_window=TimeWindow(start=time(20, 0), end=time(21, 0)),
        finalize_window=TimeWindow(start=time(8, 0), end=time(8, 20)),
    )


def test_process_updates_does_not_advance_last_update_id_after_failure(tmp_path: Path) -> None:
    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)
    update = _build_private_update(
        update_id=1,
        message_id=10,
        user_id=123,
        text="wrong-password",
    )

    config = SimpleNamespace(
        timezone_name="Europe/Minsk",
        schedule=_schedule(),
        group_message_thread_id=None,
    )
    process_updates(
        config=config,
        database_path=database_path,
        admin_password="secret",
        telegram_client=FailingTelegramClient(),
        updates=[update],
    )

    assert get_last_update_id(database_path) is None


def _build_private_update(*, update_id: int, message_id: int, user_id: int, text: str) -> Update:
    user = User(id=user_id, first_name="User", is_bot=False)
    chat = Chat(id=user_id, type="private")
    message = Message(
        message_id=message_id,
        date=None,
        chat=chat,
        from_user=user,
        text=text,
    )
    return Update(update_id=update_id, message=message)
