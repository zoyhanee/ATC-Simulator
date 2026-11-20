from __future__ import annotations

from uuid import UUID

from commands.base_command import BaseCommand
from commands.heading_command import HeadingCommand
from controller.base_controller import BaseController
from navigation.heading_math import heading_error
from runtime.observation import Observation


class HeadingController(BaseController):
    """
    Simple controller that commands observed aircraft
    to a target heading.
    """

    def __init__(
        self,
        target_heading: float,
        tolerance: float = 5.0,
        *,
        enabled: bool = True,
        controlled_aircraft_ids: set[UUID] | None = None,
    ) -> None:
        super().__init__(
            enabled=enabled,
            controlled_aircraft_ids=controlled_aircraft_ids,
        )

        self.target_heading = target_heading
        self.tolerance = tolerance

    def decide(
        self,
        observation: Observation,
    ) -> list[BaseCommand]:
        commands: list[BaseCommand] = []

        for aircraft_id, state in observation.aircraft_states.items():
            if not self.controls_aircraft(aircraft_id):
                continue

            error = heading_error(
                current=state.heading,
                target=self.target_heading,
            )

            if abs(error) <= self.tolerance:
                continue

            # Already cleared to the target heading: do not repeat.
            if state.target_heading is not None and abs(
                heading_error(state.target_heading, self.target_heading)
            ) <= self.tolerance:
                continue

            commands.append(
                HeadingCommand(
                    aircraft_id=aircraft_id,
                    heading=self.target_heading,
                )
            )

        return commands