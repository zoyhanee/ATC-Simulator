from __future__ import annotations

from commands.base_command import BaseCommand
from commands.command_queue import CommandQueue
from controller.base_controller import BaseController
from runtime.observation import Observation


class ControllerRunner:
    """
    Runs multiple controllers and queues their resulting commands.
    """

    def __init__(
        self,
        controllers: list[BaseController],
        command_queue: CommandQueue,
    ) -> None:
        self.controllers = controllers
        self.command_queue = command_queue
        # decisions of the last run (recorded by the engine)
        self.decisions: list = []

    def run(
        self,
        observation: Observation,
    ) -> None:
        self.decisions = []
        for controller in self.controllers:
            if not controller.enabled:
                continue
            
            commands: list[BaseCommand] = (
                controller.decide(observation)
            )

            for command in commands:
                if getattr(command, "origin", None) is None:
                    try:
                        command.origin = type(controller).__name__
                    except AttributeError:
                        pass
                self.command_queue.push(command)
            drain = getattr(controller, "drain_decisions", None)
            if callable(drain):
                self.decisions.extend(drain())