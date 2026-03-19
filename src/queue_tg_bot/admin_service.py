from __future__ import annotations

import logging
import sqlite3
from datetime import date
from pathlib import Path

from telegram import Update

from queue_tg_bot.command_parser import parse_command
from queue_tg_bot.carryover_service import create_carryover_from_queue, create_manual_carryover
from queue_tg_bot.create_request_service import (
    format_create_request_confirmation,
    format_poll_request_list,
    get_current_time,
    parse_create_command,
)
from queue_tg_bot.db import (
    authorize_admin,
    clear_pending_private_action,
    create_poll_request,
    delete_poll_request_by_id,
    delete_user,
    get_max_applied_swap_step,
    list_all_carryovers,
    list_all_queues,
    list_carryover_members,
    list_queue_entries,
    get_poll_request_by_id,
    get_poll_request_by_key,
    get_pending_private_action,
    get_queue_by_lesson_params,
    list_queue_snapshot_entries,
    is_admin_authorized,
    list_poll_requests,
    list_users,
    replace_queue_entries,
    replace_users,
    set_pending_private_action,
    upsert_user,
)
from queue_tg_bot.models import ScheduleConfig
from queue_tg_bot.poll_publisher import LESSON_TYPE_LABELS
from queue_tg_bot.swap_service import parse_lesson_date_for_swap
from queue_tg_bot.user_registry import format_user_entries, parse_import_payload, parse_single_user_args


logger = logging.getLogger(__name__)

HELP_TEXT = """Доступные команды администратора:
/help - показать список команд
/import_users - начать импорт списка пользователей одним следующим сообщением
/set_user <user_id> <фамилия> - добавить или изменить пользователя
/delete_user <user_id> - удалить пользователя
/show_users - показать текущий список пользователей
/show_requests - показать сохраненные заявки на публикацию опросов
/show_carryovers - показать сохраненные переносы
/show_queues - показать сохраненные очереди
/delete_request <request_id> - удалить заявку на опрос, если она еще не опубликована
/carryover <предмет> <дата> <тип> <фамилия_последнего_сдавшего> - сформировать перенос на следующее занятие
/set_carryover <предмет> <тип> <фамилия1> <фамилия2> ... - задать перенос вручную
/rollback <предмет> <дата> <тип> <шаг> - откатить очередь к указанному шагу обменов
/create <предмет> <дата> <тип> - создать новую заявку на опрос

Если вы еще не авторизованы, отправьте пароль одним сообщением."""


class AdminUpdateHandler:
    def __init__(
        self,
        database_path: Path,
        admin_password: str,
        *,
        timezone_name: str,
        schedule: ScheduleConfig,
    ) -> None:
        self.database_path = database_path
        self.admin_password = admin_password.strip()
        self.timezone_name = timezone_name
        self.schedule = schedule

    def build_response(self, update: Update) -> str | None:
        message = update.message
        if message is None or message.text is None:
            return None

        if message.chat.type != "private":
            return None

        user = message.from_user
        if user is None:
            logger.warning("Private message without from_user. Update id: %s", update.update_id)
            return None

        text = message.text.strip()
        user_id = user.id
        logger.info(
            "Processing private update. update_id=%s user_id=%s text=%r",
            update.update_id,
            user_id,
            text,
        )

        if not is_admin_authorized(self.database_path, user_id):
            return self._handle_unauthorized_user(user_id, text)

        pending_action = get_pending_private_action(self.database_path, user_id)
        if pending_action is not None:
            return self._handle_pending_action(user_id, pending_action, text)

        return self._handle_authorized_admin(user_id, text)

    def _handle_unauthorized_user(self, user_id: int, text: str) -> str:
        if text == self.admin_password:
            authorize_admin(self.database_path, user_id)
            logger.info("Admin authorized successfully. user_id=%s", user_id)
            return (
                "Пароль принят. Вы авторизованы как администратор.\n\n"
                f"{HELP_TEXT}"
            )

        logger.info("Unauthorized private message received. user_id=%s", user_id)
        return "Введите пароль администратора одним сообщением."

    def _handle_pending_action(self, user_id: int, pending_action: str, text: str) -> str:
        clear_pending_private_action(self.database_path, user_id)

        if pending_action == "import_users":
            try:
                entries = parse_import_payload(text)
                replace_users(self.database_path, entries)
                logger.info(
                    "Users imported successfully. user_id=%s imported_count=%s",
                    user_id,
                    len(entries),
                )
                return (
                    f"Импорт завершен успешно. Загружено пользователей: {len(entries)}.\n\n"
                    f"{format_user_entries(entries)}"
                )
            except ValueError as error:
                logger.info("Users import rejected. user_id=%s reason=%s", user_id, error)
                return f"Импорт отклонен.\nПричина: {error}"

        logger.warning("Unknown pending action %r for user_id=%s", pending_action, user_id)
        return "Внутренняя ошибка: неизвестное ожидаемое действие."

    def _handle_authorized_admin(self, user_id: int, text: str) -> str:
        command = parse_command(text)
        if command is None:
            return "Команда не распознана. Используйте /help."

        if command.name == "help":
            return HELP_TEXT

        if command.name == "import_users":
            set_pending_private_action(self.database_path, user_id, "import_users")
            return (
                "Ожидаю следующим сообщением список пользователей.\n"
                "Формат каждой строки: <user_id> <фамилия>\n"
                "Пример:\n"
                "123456789 Иванов\n"
                "987654321 Петров"
            )

        if command.name == "show_users":
            entries = list_users(self.database_path)
            return format_user_entries(entries)

        if command.name == "show_requests":
            records = list_poll_requests(self.database_path)
            return format_poll_request_list(records)

        if command.name == "show_carryovers":
            records = list_all_carryovers(self.database_path)
            return _format_carryover_list(self.database_path, records)

        if command.name == "show_queues":
            records = list_all_queues(self.database_path)
            return _format_queue_list(self.database_path, records)

        if command.name == "delete_request":
            return self._handle_delete_request_command(user_id, command.args)

        if command.name == "set_user":
            try:
                entry = parse_single_user_args(command.args)
                result = upsert_user(self.database_path, entry)
            except ValueError as error:
                return f"Команда /set_user отклонена.\nПричина: {error}"

            action_text = "добавлен" if result == "created" else "обновлен"
            logger.info(
                "User saved via /set_user. admin_user_id=%s target_user_id=%s action=%s",
                user_id,
                entry.user_id,
                result,
            )
            return f"Пользователь {entry.user_id} {entry.last_name} {action_text}."

        if command.name == "delete_user":
            if len(command.args) != 1 or not command.args[0].isdigit():
                return "Команда /delete_user отклонена.\nПричина: ожидается один числовой аргумент <user_id>."

            target_user_id = int(command.args[0])
            deleted = delete_user(self.database_path, target_user_id)
            if not deleted:
                return f"Пользователь с user id {target_user_id} не найден."

            logger.info(
                "User deleted via /delete_user. admin_user_id=%s target_user_id=%s",
                user_id,
                target_user_id,
            )
            return f"Пользователь с user id {target_user_id} удален."

        if command.name == "create":
            return self._handle_create_command(user_id, command.args)

        if command.name == "carryover":
            return self._handle_carryover_command(user_id, command.args)

        if command.name == "set_carryover":
            return self._handle_set_carryover_command(user_id, command.args)

        if command.name == "rollback":
            return self._handle_rollback_command(user_id, command.args)

        return (
            "Команда принята, но пока еще не реализована на этом этапе разработки.\n"
            "Используйте /help, чтобы посмотреть доступные команды."
        )

    def _handle_create_command(self, user_id: int, args: list[str]) -> str:
        now = get_current_time(self.timezone_name)

        try:
            create_command = parse_create_command(
                args,
                now=now,
                schedule=self.schedule,
            )
        except ValueError as error:
            return f"Команда /create отклонена.\nПричина: {error}"

        lesson_date_iso = create_command.lesson_date.isoformat()
        existing_request = get_poll_request_by_key(
            self.database_path,
            subject=create_command.subject,
            lesson_date=lesson_date_iso,
            lesson_type=create_command.lesson_type,
        )
        if existing_request is not None:
            request_id, publish_date, status = existing_request
            return (
                "Команда /create отклонена.\n"
                "Причина: заявка или результат для этих параметров уже существует.\n"
                f"id заявки: {request_id}\n"
                f"Предмет: {create_command.subject}\n"
                f"Дата занятия: {create_command.lesson_date:%d.%m}\n"
                f"Тип: {create_command.lesson_type}\n"
                f"Плановая дата публикации: {date.fromisoformat(publish_date):%d.%m}\n"
                f"Статус: {status}"
            )

        try:
            create_poll_request(
                self.database_path,
                subject=create_command.subject,
                lesson_date=lesson_date_iso,
                lesson_type=create_command.lesson_type,
                requested_by_user_id=user_id,
                requested_at=now.isoformat(),
                publish_date=create_command.publish_date.isoformat(),
            )
        except sqlite3.IntegrityError:
            return (
                "Команда /create отклонена.\n"
                "Причина: заявка с такими параметрами уже существует."
            )

        logger.info(
            "Poll request created. admin_user_id=%s subject=%s lesson_date=%s lesson_type=%s publish_date=%s",
            user_id,
            create_command.subject,
            create_command.lesson_date.isoformat(),
            create_command.lesson_type,
            create_command.publish_date.isoformat(),
        )
        return format_create_request_confirmation(create_command)

    def _handle_delete_request_command(self, user_id: int, args: list[str]) -> str:
        if len(args) != 1 or not args[0].isdigit():
            return (
                "Команда /delete_request отклонена.\n"
                "Причина: ожидается один числовой аргумент <request_id>."
            )

        request_id = int(args[0])
        record = get_poll_request_by_id(self.database_path, request_id=request_id)
        if record is None:
            return f"Заявка с id {request_id} не найдена."

        deleted = delete_poll_request_by_id(self.database_path, request_id=request_id)
        if not deleted:
            return (
                "Команда /delete_request не выполнена.\n"
                "Причина: заявка не была удалена."
            )

        logger.info(
            "Poll request deleted with cascade. admin_user_id=%s request_id=%s status=%s",
            user_id,
            request_id,
            record.status,
        )
        return (
            "Заявка удалена.\n"
            f"id заявки: {record.request_id}\n"
            f"Предмет: {record.subject}\n"
            f"Дата занятия: {record.lesson_date:%d.%m}\n"
            f"Тип: {record.lesson_type}\n"
            f"Статус удаленной заявки: {record.status}\n"
            "Связанные данные этой заявки также удалены."
        )

    def _handle_carryover_command(self, user_id: int, args: list[str]) -> str:
        if len(args) != 4:
            return (
                "Команда /carryover отклонена.\n"
                "Причина: ожидается формат /carryover <предмет> <дата> <тип> <фамилия>."
            )

        subject, lesson_date_raw, lesson_type, last_name = args
        if lesson_type not in {"общ", "1пг", "2пг"}:
            return "Команда /carryover отклонена.\nПричина: тип занятия должен быть одним из: общ, 1пг, 2пг."

        now = get_current_time(self.timezone_name)
        try:
            lesson_date = parse_create_command(
                [subject, lesson_date_raw, lesson_type],
                now=now.replace(hour=0, minute=0, second=0, microsecond=0),
                schedule=self.schedule,
            ).lesson_date
        except ValueError:
            try:
                day_raw, month_raw = lesson_date_raw.split(".")
                lesson_date = date(year=now.year, month=int(month_raw), day=int(day_raw))
            except (ValueError, TypeError):
                return (
                    "Команда /carryover отклонена.\n"
                    f"Причина: дата {lesson_date_raw!r} имеет неверный формат. Ожидается дд.мм."
                )

        try:
            result = create_carryover_from_queue(
                database_path=self.database_path,
                subject=subject,
                lesson_date=lesson_date.isoformat(),
                lesson_type=lesson_type,
                last_passed_last_name=last_name,
                timezone_name=self.timezone_name,
            )
        except ValueError as error:
            return f"Команда /carryover отклонена.\nПричина: {error}"

        logger.info(
            "Carryover created. admin_user_id=%s carryover_id=%s subject=%s lesson_type=%s source_lesson_date=%s members=%s",
            user_id,
            result.carryover_id,
            subject,
            lesson_type,
            lesson_date.isoformat(),
            [member.last_name for member in result.members],
        )
        lines = [
            "Перенос сформирован успешно.",
            f"id переноса: {result.carryover_id}",
            f"Предмет: {subject}",
            f"Дата исходной очереди: {lesson_date:%d.%m}",
            f"Тип: {lesson_type}",
            "Пользователи в переносе:",
        ]
        if result.replaced_members:
            lines.extend(
                [
                    "Внимание: существовавший перенос был заменен.",
                    "Старый перенос:",
                ]
            )
            lines.extend(
                f"{index}. {member.last_name}"
                for index, member in enumerate(result.replaced_members, start=1)
            )
            lines.append("Новый перенос:")
        lines.extend(f"{index}. {member.last_name}" for index, member in enumerate(result.members, start=1))
        return "\n".join(lines)

    def _handle_set_carryover_command(self, user_id: int, args: list[str]) -> str:
        if len(args) < 3:
            return (
                "Команда /set_carryover отклонена.\n"
                "Причина: ожидается формат /set_carryover <предмет> <тип> <фамилия1> <фамилия2> ..."
            )

        subject = args[0]
        lesson_type = args[1]
        last_names = args[2:]

        if lesson_type not in {"общ", "1пг", "2пг"}:
            return (
                "Команда /set_carryover отклонена.\n"
                "Причина: тип занятия должен быть одним из: общ, 1пг, 2пг."
            )

        try:
            result = create_manual_carryover(
                database_path=self.database_path,
                subject=subject,
                lesson_type=lesson_type,
                last_names=last_names,
                timezone_name=self.timezone_name,
            )
        except ValueError as error:
            return f"Команда /set_carryover отклонена.\nПричина: {error}"

        logger.info(
            "Manual carryover created. admin_user_id=%s carryover_id=%s subject=%s lesson_type=%s members=%s",
            user_id,
            result.carryover_id,
            subject,
            lesson_type,
            [member.last_name for member in result.members],
        )

        lines = [
            "Ручной перенос сформирован успешно.",
            f"id переноса: {result.carryover_id}",
            f"Предмет: {subject}",
            f"Тип: {lesson_type}",
        ]
        if result.replaced_members:
            lines.extend(
                [
                    "Внимание: существовавший перенос был заменен.",
                    "Старый перенос:",
                ]
            )
            lines.extend(
                f"{index}. {member.last_name}"
                for index, member in enumerate(result.replaced_members, start=1)
            )
            lines.append("Новый перенос:")
        else:
            lines.append("Пользователи в переносе:")

        lines.extend(
            f"{index}. {member.last_name}"
            for index, member in enumerate(result.members, start=1)
        )
        return "\n".join(lines)

    def _handle_rollback_command(self, user_id: int, args: list[str]) -> str:
        if len(args) != 4:
            return (
                "Команда /rollback отклонена.\n"
                "Причина: ожидается формат /rollback <предмет> <дата> <тип> <шаг>."
            )

        subject, lesson_date_raw, lesson_type, step_raw = args
        if lesson_type not in {"общ", "1пг", "2пг"}:
            return (
                "Команда /rollback отклонена.\n"
                "Причина: тип занятия должен быть одним из: общ, 1пг, 2пг."
            )

        if not step_raw.isdigit():
            return (
                "Команда /rollback отклонена.\n"
                "Причина: шаг должен быть неотрицательным целым числом."
            )

        try:
            lesson_date = parse_lesson_date_for_swap(lesson_date_raw, self.timezone_name)
        except ValueError as error:
            return f"Команда /rollback отклонена.\nПричина: {error}"

        queue_record = get_queue_by_lesson_params(
            self.database_path,
            subject=subject,
            lesson_date=lesson_date.isoformat(),
            lesson_type=lesson_type,
        )
        if queue_record is None:
            return "Команда /rollback отклонена.\nПричина: очередь с такими параметрами не найдена."

        target_step = int(step_raw)
        total_steps = get_max_applied_swap_step(
            self.database_path,
            queue_id=queue_record.queue_id,
        )
        snapshot_entries = list_queue_snapshot_entries(
            self.database_path,
            queue_id=queue_record.queue_id,
            step_number=target_step,
        )
        if not snapshot_entries:
            return (
                "Команда /rollback отклонена.\n"
                f"Причина: шаг {target_step} для этой очереди не найден."
            )

        replace_queue_entries(
            self.database_path,
            queue_id=queue_record.queue_id,
            entries=snapshot_entries,
        )
        logger.info(
            "Queue rolled back. admin_user_id=%s queue_id=%s subject=%s lesson_date=%s lesson_type=%s target_step=%s total_steps=%s",
            user_id,
            queue_record.queue_id,
            subject,
            lesson_date.isoformat(),
            lesson_type,
            target_step,
            total_steps,
        )
        return _format_rollback_response(
            subject=subject,
            lesson_date=lesson_date,
            lesson_type=lesson_type,
            step_number=target_step,
            total_steps=total_steps,
            entries=snapshot_entries,
        )


def _format_rollback_response(
    *,
    subject: str,
    lesson_date: date,
    lesson_type: str,
    step_number: int,
    total_steps: int,
    entries,
) -> str:
    lines = [
        "Откат очереди выполнен.",
        f"Очередь: {subject} {lesson_date:%d.%m} {LESSON_TYPE_LABELS[lesson_type]}",
        f"Шаг: {step_number}/{total_steps}",
        "",
    ]
    carryover_count = sum(1 for entry in entries if entry.is_carryover)
    for index, entry in enumerate(entries, start=1):
        lines.append(f"{index}. {entry.last_name}")
        if carryover_count and index == carryover_count:
            lines.append("---")
    return "\n".join(lines)


def _format_carryover_list(database_path: Path, records) -> str:
    if not records:
        return "Сохраненных переносов пока нет."

    lines = ["Сохраненные переносы:"]
    for record in records:
        lines.append(
            f"[{record.carryover_id}] {record.subject} {record.source_lesson_date:%d.%m} "
            f"{record.lesson_type} | создано: {record.created_at:%d.%m %H:%M} | статус: {record.status}"
        )
        members = list_carryover_members(database_path, carryover_id=record.carryover_id)
        if not members:
            lines.append("  (список пуст)")
            continue
        lines.append("  Участники:")
        lines.extend(f"  {index}. {member.last_name}" for index, member in enumerate(members, start=1))
    return "\n".join(lines)


def _format_queue_list(database_path: Path, records) -> str:
    if not records:
        return "Сохраненных очередей пока нет."

    lines = ["Сохраненные очереди:"]
    for record in records:
        lines.append(
            f"[{record.queue_id}] {record.subject} {record.lesson_date:%d.%m} "
            f"{record.lesson_type} | создано: {record.created_at:%d.%m %H:%M} | статус: {record.status}"
        )
        entries = list_queue_entries(database_path, queue_id=record.queue_id)
        if not entries:
            lines.append("  (очередь пуста)")
            continue

        carryover_count = sum(1 for entry in entries if entry.is_carryover)
        for index, entry in enumerate(entries, start=1):
            lines.append(f"  {index}. {entry.last_name}")
            if carryover_count and index == carryover_count:
                lines.append("  ---")
    return "\n".join(lines)
