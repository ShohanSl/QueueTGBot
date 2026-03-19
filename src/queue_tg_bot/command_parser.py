from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True, frozen=True)
class ParsedCommand:
    name: str
    raw_text: str
    args: list[str]


def parse_command(text: str) -> ParsedCommand | None:
    stripped = text.strip()
    if not stripped.startswith("/"):
        return None

    parts = stripped.split()
    command_name = parts[0][1:]
    if not command_name:
        return None

    return ParsedCommand(name=command_name.lower(), raw_text=stripped, args=parts[1:])
