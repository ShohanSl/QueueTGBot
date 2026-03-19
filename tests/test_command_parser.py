from queue_tg_bot.command_parser import parse_command


def test_parse_command_returns_name_and_args() -> None:
    parsed = parse_command("/create АПК 18.03 2пг")

    assert parsed is not None
    assert parsed.name == "create"
    assert parsed.args == ["АПК", "18.03", "2пг"]


def test_parse_command_returns_none_for_plain_text() -> None:
    assert parse_command("hello") is None
