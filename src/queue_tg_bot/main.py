from __future__ import annotations

import logging

from datetime import datetime
from zoneinfo import ZoneInfo

from telegram import Update

from queue_tg_bot.admin_service import AdminUpdateHandler
from queue_tg_bot.cleanup_service import cleanup_old_data
from queue_tg_bot.config import load_config
from queue_tg_bot.db import get_last_update_id, initialize_database, save_poll_answer, set_last_update_id
from queue_tg_bot.logging_config import configure_logging
from queue_tg_bot.poll_publisher import publish_pending_polls
from queue_tg_bot.queue_builder import build_and_publish_queues
from queue_tg_bot.schedule_runner import RunMode, detect_run_mode
from queue_tg_bot.sleep_manager import finalize_run
from queue_tg_bot.swap_service import process_swaps_and_publish_final_queues
from queue_tg_bot.telegram_client import TelegramClient


logger = logging.getLogger(__name__)


def main() -> None:
    config = load_config()
    log_path = configure_logging(config.log_dir)
    logger.info("Application started. Log file: %s", log_path)

    initialize_database(config.database_path)
    logger.info("Database initialized at %s", config.database_path)

    telegram_client = TelegramClient(config.bot_token)
    telegram_client.validate_token_presence()

    run_mode = detect_run_mode(config.schedule, config.timezone_name)
    logger.info("Detected run mode: %s", run_mode)

    updates = fetch_updates(
        database_path=config.database_path,
        telegram_client=telegram_client,
    )

    process_updates(
        config=config,
        database_path=config.database_path,
        admin_password=config.admin_password,
        telegram_client=telegram_client,
        updates=updates,
    )

    if run_mode == RunMode.CREATE_POLLS:
        try:
            result = publish_pending_polls(
                database_path=config.database_path,
                telegram_client=telegram_client,
                group_chat_id=config.group_chat_id,
                group_message_thread_id=config.group_message_thread_id,
                timezone_name=config.timezone_name,
            )
            logger.info(
                "Poll publishing finished. published_count=%s published_request_ids=%s",
                result.published_count,
                result.published_request_ids,
            )
        except Exception:
            logger.exception("Poll publishing mode failed. Continuing in degraded mode.")

    if run_mode == RunMode.BUILD_QUEUES:
        try:
            result = build_and_publish_queues(
                database_path=config.database_path,
                telegram_client=telegram_client,
                group_chat_id=config.group_chat_id,
                group_message_thread_id=config.group_message_thread_id,
                timezone_name=config.timezone_name,
            )
            logger.info(
                "Queue building finished. built_count=%s built_request_ids=%s",
                result.built_count,
                result.built_request_ids,
            )
        except Exception:
            logger.exception("Queue building mode failed. Continuing in degraded mode.")

    if run_mode == RunMode.FINALIZE_QUEUES:
        try:
            result = process_swaps_and_publish_final_queues(
                database_path=config.database_path,
                updates=updates,
                telegram_client=telegram_client,
                group_chat_id=config.group_chat_id,
                group_message_thread_id=config.group_message_thread_id,
                timezone_name=config.timezone_name,
            )
            logger.info(
                "Queue finalization finished. processed_count=%s rejected_count=%s finalized_queue_ids=%s",
                result.processed_count,
                result.rejected_count,
                result.finalized_queue_ids,
            )
        except Exception:
            logger.exception("Queue finalization mode failed. Continuing in degraded mode.")

    cleanup_result = cleanup_old_data(config.database_path)
    logger.info(
        "Old data cleanup finished. deleted_request_ids=%s deleted_carryover_ids=%s cleared_snapshot_queue_ids=%s",
        cleanup_result.deleted_request_ids,
        cleanup_result.deleted_carryover_ids,
        cleanup_result.cleared_snapshot_queue_ids,
    )
    telegram_stats = telegram_client.get_stats()
    logger.info(
        "Telegram client summary. total_calls=%s successful_calls=%s retried_calls=%s transient_failures=%s permanent_failures=%s",
        telegram_stats.total_calls,
        telegram_stats.successful_calls,
        telegram_stats.retried_calls,
        telegram_stats.transient_failures,
        telegram_stats.permanent_failures,
    )

    # To avoid accidental suspension on manual runs outside time windows,
    # only request system sleep when the bot actually ran a scenario.
    if run_mode != RunMode.IDLE:
        finalize_run(config.sleep_enabled)
    else:
        logger.info("Run mode is IDLE. Sleep request is skipped.")

    logger.info("Application finished.")


def fetch_updates(database_path, telegram_client: TelegramClient) -> list[Update]:
    last_update_id = get_last_update_id(database_path)
    offset = None if last_update_id is None else last_update_id + 1
    try:
        updates = telegram_client.get_all_updates_sync(offset=offset)
    except Exception:
        logger.exception("Failed to fetch updates from Telegram. Continuing with empty update list.")
        return []

    if not updates:
        logger.info("No new updates found.")
        return []

    logger.info("Received %s updates from Telegram.", len(updates))
    return updates


def process_updates(
    config,
    database_path,
    admin_password: str,
    telegram_client: TelegramClient,
    updates: list[Update],
) -> None:
    if not updates:
        return

    handler = AdminUpdateHandler(
        database_path=database_path,
        admin_password=admin_password,
        timezone_name=config.timezone_name,
        schedule=config.schedule,
    )

    for update in updates:
        try:
            logger.info("Handling update_id=%s", update.update_id)
            persist_poll_answer_update(
                config=config,
                database_path=database_path,
                update=update,
            )
            response = handler.build_response(update)
            message = update.message
            if response is None or message is None:
                continue

            telegram_client.send_message_sync(chat_id=message.chat_id, text=response)
            logger.info(
                "Response sent to private chat. user_id=%s update_id=%s",
                message.from_user.id if message.from_user else "unknown",
                update.update_id,
            )
            set_last_update_id(database_path, update.update_id)
        except Exception:
            logger.exception("Failed to process update_id=%s", update.update_id)
            logger.warning(
                "Stopping update processing without advancing last_update_id after failure. failed_update_id=%s",
                update.update_id,
            )
            break


def persist_poll_answer_update(config, database_path, update: Update) -> None:
    if update.poll_answer is None:
        return

    answered_at = datetime.now(ZoneInfo(config.timezone_name)).isoformat()
    save_poll_answer(
        database_path,
        poll_id=update.poll_answer.poll_id,
        user_id=update.poll_answer.user.id,
        option_ids=list(update.poll_answer.option_ids),
        answered_at=answered_at,
    )
    logger.info(
        "Poll answer saved. poll_id=%s user_id=%s option_ids=%s",
        update.poll_answer.poll_id,
        update.poll_answer.user.id,
        update.poll_answer.option_ids,
    )


if __name__ == "__main__":
    main()
