from __future__ import annotations

from uuid import UUID

from commands.speed_command import SpeedCommand
from controller.base_controller import BaseController
from runtime.observation import Observation


class SpeedController(BaseController):
    """
    Controls aircraft ground speed toward a target speed.
    """

    def __init__(
        self,
        target_speed: float,
        tolerance: float = 0.0,
        *,
        enabled: bool = True,
        controlled_aircraft_ids: set[UUID] | None = None,
    ) -> None:
        super().__init__(
            enabled=enabled,
            controlled_aircraft_ids=controlled_aircraft_ids,
        )

        self.target_speed = target_speed
        self.tolerance = tolerance

    def decide(
        self,
        observation: Observation,
    ) -> list[SpeedCommand]:
        commands: list[SpeedCommand] = []

        for aircraft_id, state in observation.aircraft_states.items():
            if not self.controls_aircraft(aircraft_id):
                continue

            current_speed = state.ground_speed
            error = self.target_speed - current_speed

            if abs(error) <= self.tolerance:
                continue

            # Already assigned the target speed: do not repeat.
            if state.target_speed is not None and abs(
                state.target_speed - self.target_speed
            ) <= self.tolerance:
                continue

            commands.append(
                SpeedCommand(
                    aircraft_id=aircraft_id,
                    ground_speed=self.target_speed,
                )
            )

        return commands