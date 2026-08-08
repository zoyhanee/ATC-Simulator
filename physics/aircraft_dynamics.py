from __future__ import annotations

from knowledge.aircraft import Aircraft
from physics.kinematics import Kinematics
from runtime.world import World


class AircraftDynamics:
    """
    Updates aircraft state using kinematic models.
    """

    @staticmethod
    def update(
        aircraft: Aircraft,
        dt: float,
    ) -> None:
        """
        Update the state of a single aircraft.
        """

        state = aircraft.state

        state.location = Kinematics.move(
            location=state.location,
            heading=state.heading,
            ground_speed=state.ground_speed,
            vertical_speed=state.vertical_speed,
            dt=dt,
        )

    @staticmethod
    def update_world(
        world: World,
        dt: float,
    ) -> None:
        """
        Update all aircraft in the world.
        """

        for aircraft in world.aircraft():
            AircraftDynamics.update(
                aircraft,
                dt,
            )