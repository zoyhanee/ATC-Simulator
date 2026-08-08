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

        command.validate(self.world)

        if not self.authority.has_control(
            command.aircraft_id,
        ):
            raise PermissionError(
                "Controller does not have authority "
                "over the target aircraft."
            )

        command.execute(self.world)

        return CommandResult(
            success=True,
            command=command,
        )