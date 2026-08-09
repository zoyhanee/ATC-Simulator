from __future__ import annotations

from commands.vertical_speed_command import VerticalSpeedCommand
from controller.base_controller import BaseController
from runtime.observation import Observation


class VerticalSpeedController(BaseController):
    """
    Controller that commands aircraft toward a target vertical speed.
    """

    def __init__(
        self,
        target_vertical_speed: float,
        tolerance: float = 10.0,
    ) -> None:
        self.target_vertical_speed = target_vertical_speed
        self.tolerance = tolerance

    def decide(
        self,
        observation: Observation,
    ) -> list[VerticalSpeedCommand]:
        commands: list[VerticalSpeedCommand] = []

        for aircraft_id, state in observation.aircraft_states.items():
            current_vertical_speed = state.vertical_speed

            error = (
                self.target_vertical_speed
                - current_vertical_speed
            )

            if abs(error) <= self.tolerance:
                continue

            commands.append(
                VerticalSpeedCommand(
                    aircraft_id=aircraft_id,
                    vertical_speed=self.target_vertical_speed,
                )
            )

        return commands