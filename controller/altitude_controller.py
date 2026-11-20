from __future__ import annotations

from uuid import UUID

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
        *,
        enabled: bool = True,
        controlled_aircraft_ids: set[UUID] | None = None,
    ) -> None:
        super().__init__(
            enabled=enabled,
            controlled_aircraft_ids=controlled_aircraft_ids,
        )

        self.target_altitude = target_altitude
        self.tolerance = tolerance

    def decide(
        self,
        observation: Observation,
    ) -> list[AltitudeCommand]:
        commands: list[AltitudeCommand] = []

        for aircraft_id, state in observation.aircraft_states.items():
            if not self.controls_aircraft(aircraft_id):
                continue

            current_altitude = state.location.altitude
            error = self.target_altitude - current_altitude

            if abs(error) <= self.tolerance:
                continue

            # Already cleared to the target level: do not repeat.
            if state.target_altitude is not None and abs(
                state.target_altitude - self.target_altitude
            ) <= self.tolerance:
                continue

            commands.append(
                AltitudeCommand(
                    aircraft_id=aircraft_id,
                    altitude=self.target_altitude,
                )
            )

        return commands