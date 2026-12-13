from __future__ import annotations

from dataclasses import dataclass

from commands.authority import ControlAuthority
from commands.base_command import BaseCommand
from commands.command_result import CommandResult
from runtime.world import World


@dataclass(slots=True)
class CommandProcessor:
    """
    Processes controller commands against the simulation world.
    """

    world: World
    authority: ControlAuthority

    def process(
        self,
        command: BaseCommand,
    ) -> CommandResult:
        """
        Validate, authorize, and execute a command.
        """

        self._validate(command)
        self._authorize(command)
        self._execute(command)

        return self._success_result(command)

    def check(
        self,
        command: BaseCommand,
    ) -> None:
        """
        Validate and authorize without executing: on the control
        boundary (runtime.control_boundary) the simulator's
        pseudo-pilot executes the cleared flight commands.
        """

        self._validate(command)
        self._authorize(command)

    def _validate(
        self,
        command: BaseCommand,
    ) -> None:
        """
        Validate the command against the current world.
        """

        command.validate(self.world)

    def _authorize(
        self,
        command: BaseCommand,
    ) -> None:
        """
        Verify controller authority over the target aircraft.
        """

        if not getattr(command, "requires_authority", True):
            return

        if self.authority.has_control(
            command.aircraft_id,
        ):
            return

        raise PermissionError(
            "Controller does not have authority "
            "over the target aircraft."
        )

    def _execute(
        self,
        command: BaseCommand,
    ) -> None:
        """
        Execute the validated and authorized command.
        """

        command.execute(self.world)

    def _success_result(
        self,
        command: BaseCommand,
    ) -> CommandResult:
        """
        Create a successful command result.
        """

        return CommandResult(
            success=True,
            command=command,
        )