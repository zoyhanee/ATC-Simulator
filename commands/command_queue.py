from __future__ import annotations

from collections import deque

from commands.base_command import BaseCommand


class CommandQueue:
    """
    FIFO queue for pending commands.
    """

    def __init__(self) -> None:
        self._commands: deque[BaseCommand] = deque()

    def push(
        self,
        command: BaseCommand,
    ) -> None:
        self._commands.append(command)

    def pop(self) -> BaseCommand:
        return self._commands.popleft()

    def empty(self) -> bool:
        return not self._commands
    
    def clear(self) -> None:
        """
        Remove all queued commands.
        """

        self._commands.clear()