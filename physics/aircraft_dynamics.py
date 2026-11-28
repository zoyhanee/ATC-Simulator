from __future__ import annotations

from knowledge.aircraft import Aircraft
from knowledge.location import Location
from navigation.heading_math import heading_error
from physics.kinematics import Kinematics
from runtime.world import World


class AircraftDynamics:
    """
    Moves actual aircraft state toward the commanded targets within
    performance limits (turn rate, climb/descent rate, acceleration),
    then integrates position.
    """

    @staticmethod
    def update(
        aircraft: Aircraft,
        dt: float,
    ) -> None:
        if dt <= 0:
            return

        state = aircraft.state
        perf = aircraft.performance

        AircraftDynamics._speed_target(state, perf)
        AircraftDynamics._update_heading(state, perf.turn_rate_at(state.ground_speed), dt)
        AircraftDynamics._update_speed(state, perf.acceleration_kt_s, dt)
        delta_altitude = AircraftDynamics._update_vertical(
            state,
            perf.climb_rate_fpm,
            perf.descent_rate_fpm,
            dt,
        )

        moved = Kinematics.move(
            location=state.location,
            heading=state.heading,
            ground_speed=state.ground_speed,
            vertical_speed=0.0,
            dt=dt,
        )

        state.location = Location(
            latitude=moved.latitude,
            longitude=moved.longitude,
            altitude=state.location.altitude + delta_altitude,
        )

        if state.fuel_minutes is not None:
            state.fuel_minutes = max(0.0, state.fuel_minutes - dt / 60.0)

    @staticmethod
    def _speed_target(state, perf) -> None:
        """
        Assigned Mach or normal cruise -> target speed (kt TAS) at
        the current altitude.
        """

        altitude = state.location.altitude
        if state.target_mach is not None:
            from knowledge.atmosphere import mach_to_kt

            state.target_speed = min(perf.max_speed_kt, max(perf.min_speed_kt, mach_to_kt(state.target_mach, altitude)))
        elif state.cruise_speed:
            state.target_speed = perf.cruise_speed_at(altitude)

    @staticmethod
    def _update_heading(state, turn_rate: float, dt: float) -> None:
        target = state.target_heading

        if target is None:
            return

        target %= 360.0
        error = heading_error(state.heading, target)
        max_turn = turn_rate * dt

        if state.turn_direction == "R" and error < 0 and abs(error) > max_turn:
            error += 360.0
        elif state.turn_direction == "L" and error > 0 and abs(error) > max_turn:
            error -= 360.0

        if abs(error) <= max_turn:
            state.heading = target
            state.turn_direction = None
            return

        step = max_turn if error > 0 else -max_turn
        state.heading = (state.heading + step) % 360.0

    @staticmethod
    def _update_speed(state, acceleration: float, dt: float) -> None:
        target = state.target_speed

        if target is None:
            return

        error = target - state.ground_speed
        max_change = acceleration * dt

        if abs(error) <= max_change:
            state.ground_speed = target
        else:
            state.ground_speed += max_change if error > 0 else -max_change

    @staticmethod
    def _update_vertical(
        state,
        climb_rate: float,
        descent_rate: float,
        dt: float,
    ) -> float:
        """
        Update vertical speed and return the altitude change (ft).
        """

        target = state.target_altitude

        if target is None:
            return state.vertical_speed * dt / 60.0

        error = target - state.location.altitude

        if abs(error) < 1.0:
            state.vertical_speed = 0.0
            return error

        rate = climb_rate if error > 0 else -descent_rate
        change = rate * dt / 60.0

        if abs(change) >= abs(error):
            state.vertical_speed = 0.0
            return error

        state.vertical_speed = rate
        return change

    @staticmethod
    def update_world(
        world: World,
        dt: float,
    ) -> None:
        for aircraft in world.aircraft():
            AircraftDynamics.update(aircraft, dt)
