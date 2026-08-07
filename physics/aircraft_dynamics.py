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
        state = aircraft.state

        state.location = Kinematics.move(
            location=state.location,
            heading=state.heading,
            ground_speed=state.ground_speed,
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

        for entity in world.entities.values():

            if isinstance(entity, Aircraft):
                AircraftDynamics.update(
                    entity,
                    dt,
                )