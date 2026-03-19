import pytest

from queue_tg_bot.user_registry import format_user_entries, parse_import_payload, parse_single_user_args


def test_parse_import_payload_accepts_multiline_list() -> None:
    entries = parse_import_payload("123 Иванов\n456 Петров")

    assert len(entries) == 2
    assert entries[0].user_id == 123
    assert entries[0].last_name == "Иванов"
    assert entries[1].user_id == 456
    assert entries[1].last_name == "Петров"


def test_parse_import_payload_rejects_duplicate_user_ids() -> None:
    with pytest.raises(ValueError, match="дублирующийся user id"):
        parse_import_payload("123 Иванов\n123 Петров")


def test_parse_import_payload_rejects_duplicate_last_names() -> None:
    with pytest.raises(ValueError, match="дублирующаяся фамилия"):
        parse_import_payload("123 Иванов\n456 Иванов")


def test_parse_single_user_args_parses_expected_format() -> None:
    entry = parse_single_user_args(["123", "Иванов"])

    assert entry.user_id == 123
    assert entry.last_name == "Иванов"


def test_format_user_entries_handles_empty_list() -> None:
    assert format_user_entries([]) == "Список пользователей пуст."
