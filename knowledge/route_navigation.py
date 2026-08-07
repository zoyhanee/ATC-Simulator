from __future__ import annotations

from dataclasses import dataclass

from knowledge.navigation import BaseNavigation
from knowledge.navigation_target import NavigationTarget
from knowledge.route import Route
from knowledge.route_leg import RouteLeg


@dataclass(slots=True)
class RouteNavigation(BaseNavigation):
    """
    Navigation strategy that follows a predefined route.
    """

    route: Route

    current_leg_index: int = 0

    def current_leg(self) -> RouteLeg | None:
        """
        Return the current route leg.
        """
        if self.completed():
            return None

        return self.route.legs[self.current_leg_index]

    def current_target(self) -> NavigationTarget | None:
        """
        Return the current navigation target.
        """
        leg = self.current_leg()

        if leg is None:
            return None

        return leg.end

    def advance(self) -> bool:
        """
        Advance to the next route leg.

        Returns
        -------
        bool
            True if the navigation advanced successfully.
            False if the route is already complete.
        """
        if self.completed():
            return False

        self.current_leg_index += 1
        return True

    def completed(self) -> bool:
        """
        Return True if all route legs have been completed.
        """
        return self.current_leg_index >= len(self.route)

    def reset(self) -> None:
        """
        Reset navigation to the first route leg.
        """
        self.current_leg_index = 0