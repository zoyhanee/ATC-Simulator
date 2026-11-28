from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from commands.base_command import BaseCommand
from knowledge.atmosphere import mach_to_kt
from runtime.world import World


@dataclass(slots=True)
class SpeedCommand(BaseCommand):
    """
    Assign a speed: knots (treated as ground speed until a wind model
    is introduced) or Mach (converted with altitude every step).
    The aircraft keeps it until another speed or ResumeCruiseCommand.
    """

    aircraft_id: UUID
    ground_speed: float | None = None
    issuer: str | None = None
    mach: float | None = None

    def validate(
        self,
        world: World,
    ) -> None:
        if (self.ground_speed is None) == (self.mach is None):
            raise ValueError("Give either a speed in knots or a Mach number.")
        aircraft = self.require_aircraft(world)
        perf = aircraft.performance

        if self.mach is not None:
            if not 0.3 <= self.mach <= 2.0:
                raise ValueError(f"Mach {self.mach:.2f} out of range.")
            speed = mach_to_kt(self.mach, aircraft.state.location.altitude)
        else:
            if self.ground_speed < 0.0:
                raise ValueError("Ground speed must be non-negative.")
            speed = self.ground_speed

        if speed > 0.0 and not (perf.min_speed_kt <= speed <= perf.max_speed_kt):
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

        state = aircraft.state
        state.cruise_speed = False
        if self.mach is not None:
            state.target_mach = self.mach
        else:
            state.target_mach = None
            state.target_speed = self.ground_speed


@dataclass(slots=True)
class ResumeCruiseCommand(BaseCommand):
    """
    Cancel the speed restriction: resume the normal cruise speed of
    the type (fighters: cruise Mach).
    """

    aircraft_id: UUID
    issuer: str | None = None

    def validate(self, world: World) -> None:
        self.require_aircraft(world)

    def execute(self, world: World) -> None:
        aircraft = self.get_aircraft(world)
        if aircraft is None:
            return
        aircraft.state.target_mach = None
        aircraft.state.cruise_speed = True
