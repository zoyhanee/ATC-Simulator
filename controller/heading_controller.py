from __future__ import annotations

from commands.base_command import BaseCommand
from commands.heading_command import HeadingCommand
from controller.base_controller import BaseController
from runtime.observation import Observation
from navigation.heading_math import heading_error


class HeadingController(BaseController):
    """
    Simple controller that commands all observed aircraft
    to a target heading.
    """

    def __init__(
        self,
        target_heading: float,
        tolerance: float = 5.0,
    ) -> None:
        self.target_heading = target_heading
        self.tolerance = tolerance

    def decide(
        self,
        observation: Observation,
    ) -> list[BaseCommand]:
        commands: list[BaseCommand] = []

        for aircraft_id, state in observation.aircraft_states.items():
            error = heading_error(
                current=state.heading,
                target=self.target_heading,
            )

            if abs(error) <= self.tolerance:
                continue

            commands.append(
                HeadingCommand(
                    aircraft_id=aircraft_id,
                    heading=self.target_heading,
                )
            )

        return commands