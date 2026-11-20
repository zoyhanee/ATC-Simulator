from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from commands.base_command import BaseCommand
from runtime.world import World


@dataclass(slots=True)
class SpeedCommand(BaseCommand):
    """
    Assign a speed (kt). Treated as ground speed until a wind
    model is introduced.
    """

    aircraft_id: UUID
    ground_speed: float
    issuer: str | None = None

    def validate(
        self,
        world: World,
    ) -> None:
        if self.ground_speed < 0.0:
            raise ValueError(
                "Ground speed must be non-negative."
            )

        aircraft = self.require_aircraft(world)
        perf = aircraft.performance

        if self.ground_speed > 0.0 and not (
            perf.min_speed_kt <= self.ground_speed <= perf.max_speed_kt
        ):
            raise ValueError(
                f"Speed outside {perf.type_code} envelope "
                f"({perf.min_speed_kt:.0f}-{perf.max_speed_kt:.0f} kt)."
            )

    def execute(
        self,
        world: World,
    ) -> None:
        aircraft = self.get_aircraft(world)

        if aircraft is None:
            return

        aircraft.state.target_speed = self.ground_speed
