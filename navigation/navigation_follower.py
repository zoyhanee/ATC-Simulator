from knowledge.aircraft import Aircraft
from navigation.navigation_math import NavigationMath
from runtime.world import World


class NavigationFollower:
    """
    Updates aircraft heading toward its current navigation target.
    """

    @staticmethod
    def update(
        aircraft: Aircraft,
    ) -> None:
        """
        Update the heading of a single aircraft.
        """

        navigation = aircraft.navigation

        if navigation is None:
            return

        target = navigation.current_target()

        if target is None:
            return

        aircraft.state.heading = NavigationMath.bearing(
            aircraft.state.location,
            target.location,
        )

    @staticmethod
    def update_world(
        world: World,
    ) -> None:
        """
        Update navigation for all aircraft in the world.
        """

        for aircraft in world.aircraft():
            NavigationFollower.update(aircraft)