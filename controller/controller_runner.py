from __future__ import annotations

from commands.base_command import BaseCommand
from commands.command_queue import CommandQueue
from controller.base_controller import BaseController
from runtime.observation import Observation


class ControllerRunner:
    """
    Runs a controller and queues its resulting commands.
    """

    def __init__(
        self,
        controller: BaseController,
        command_queue: CommandQueue,
    ) -> None:
        self.controller = controller
        self.command_queue = command_queue

    def run(
        self,
        observation: Observation,
    ) -> None:
        commands: list[BaseCommand] = (
            self.controller.decide(observation)
        )

        for command in commands:
            self.command_queue.push(command)