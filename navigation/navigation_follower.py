from __future__ import annotations

from knowledge.aircraft import Aircraft
from knowledge.nav_mode import NavMode
from navigation.navigation_math import NavigationMath
from runtime.world import World


class NavigationFollower:
    """
    Lateral guidance: converts the active navigation into a target
    heading. The aircraft dynamics then turn the aircraft toward the
    target heading at its turn rate.

    Only aircraft in LNAV mode follow their navigation. Aircraft in
    HEADING mode keep the assigned heading (radar vector), aircraft
    in HOLD mode fly their holding pattern.
    """

    @staticmethod
    def update(
        aircraft: Aircraft,
        dt: float = 1.0,
    ) -> None:
        if aircraft.nav_mode is NavMode.HOLD:
            holding = aircraft.holding
            if holding is None:
                return
            heading, direction = holding.guide(
                aircraft.state.location,
                aircraft.state.heading,
                dt,
            )
            aircraft.state.target_heading = heading
            aircraft.state.turn_direction = direction
            return

        if aircraft.nav_mode is not NavMode.LNAV:
            return

        navigation = aircraft.navigation

        if navigation is None:
            return

        target = navigation.current_target()

        if target is None:
            return

        aircraft.state.target_heading = NavigationMath.bearing(
            aircraft.state.location,
            target.location,
        )
        aircraft.state.turn_direction = None

    @staticmethod
    def update_world(
        world: World,
        dt: float = 1.0,
    ) -> None:
        for aircraft in world.aircraft():
            NavigationFollower.update(aircraft, dt)
