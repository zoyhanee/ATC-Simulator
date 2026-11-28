from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from commands.base_command import BaseCommand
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

        aircraft.navigation = RouteNavigation(
            route=Route(legs=[RouteLeg(start=None, end=self.fix)]),
        )
        aircraft.nav_mode = NavMode.LNAV
        aircraft.holding = None
        aircraft.state.turn_direction = None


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

        aircraft.nav_mode = NavMode.LNAV
        aircraft.holding = None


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

        inbound = self.inbound_course

        if inbound is None:
            inbound = initial_bearing_deg(
                aircraft.state.location,
                self.fix.location,
            )

        aircraft.holding = HoldingPattern(
            fix_id=self.fix.identifier,
            fix=self.fix.location,
            inbound_course=inbound % 360.0,
            leg_seconds=self.leg_seconds,
            right_turns=self.right_turns,
        )
        aircraft.nav_mode = NavMode.HOLD

        if self.speed is not None:
            aircraft.state.cruise_speed = False
            aircraft.state.target_mach = None
            aircraft.state.target_speed = self.speed
