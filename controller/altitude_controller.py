from __future__ import annotations

from commands.altitude_command import AltitudeCommand
from controller.base_controller import BaseController
from runtime.observation import Observation


class AltitudeController(BaseController):
    """
    Controls aircraft altitude toward a target altitude.
    """

    def __init__(
        self,
        target_altitude: float,
        tolerance: float = 0.0,
    ) -> None:
        self.target_altitude = target_altitude
        self.tolerance = tolerance

    def decide(
        self,
        observation: Observation,
    ) -> list[AltitudeCommand]:
        commands: list[AltitudeCommand] = []

        for aircraft_id, state in observation.aircraft_states.items():
            current_altitude = state.location.altitude
            error = self.target_altitude - current_altitude

            if abs(error) <= self.tolerance:
                continue

            commands.append(
                AltitudeCommand(
                    aircraft_id=aircraft_id,
                    altitude=self.target_altitude,
                )
            )

        return commands