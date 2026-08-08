from __future__ import annotations

from dataclasses import dataclass

from commands.base_command import BaseCommand


@dataclass(frozen=True, slots=True)
class CommandResult:
    """
    Result of executing a command.
    """

    success: bool
    command: BaseCommand
    error: str | None = None