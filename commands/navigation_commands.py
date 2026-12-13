from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from commands.base_command import BaseCommand
from sim import pilot  # the pseudo-pilot flies cleared commands (slice B)
from knowledge.geodesy import initial_bearing_deg
from knowledge.nav_mode import NavMode
from knowledge.route import Route
from knowledge.route_leg import RouteLeg
from knowledge.route_navigation import RouteNavigation
from knowledge.waypoint import Waypoint
from navigation.holding import HoldingPattern
from runtime.world import World


@dataclass(slots=True)
class DirectToCommand(BaseCommand):
    """
    Proceed direct to a fix.
    """

    aircraft_id: UUID
    fix: Waypoint
    issuer: str | None = None

    def validate(self, world: World) -> None:
        self.require_aircraft(world)

    def execute(self, world: World) -> None:
        aircraft = self.get_aircraft(world)
        if aircraft is None:
            return
        pilot.direct_to(aircraft, self.fix)


@dataclass(slots=True)
class ResumeNavigationCommand(BaseCommand):
    """
    Resume own navigation after radar vectors.
    """

    aircraft_id: UUID
    issuer: str | None = None

    def validate(self, world: World) -> None:
        aircraft = self.require_aircraft(world)

        if aircraft.navigation is None:
            raise ValueError("Aircraft has no navigation to resume.")

    def execute(self, world: World) -> None:
        aircraft = self.get_aircraft(world)
        if aircraft is None:
            return
        pilot.resume_navigation(aircraft)


@dataclass(slots=True)
class HoldCommand(BaseCommand):
    """
    Hold at a fix (racetrack pattern).

    inbound_course None -> inbound course = present bearing to fix.
    """

    aircraft_id: UUID
    fix: Waypoint
    inbound_course: float | None = None
    leg_seconds: float = 60.0
    right_turns: bool = True
    speed: float | None = None
    issuer: str | None = None

    def validate(self, world: World) -> None:
        self.require_aircraft(world)

        if self.leg_seconds <= 0:
            raise ValueError("Holding leg time must be positive.")

    def execute(self, world: World) -> None:
        aircraft = self.get_aircraft(world)
        if aircraft is None:
            return
        pilot.hold(aircraft, self.fix, self.inbound_course, self.leg_seconds, self.right_turns, self.speed)
