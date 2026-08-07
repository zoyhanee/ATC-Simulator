from __future__ import annotations

from dataclasses import dataclass

from knowledge.navigation import BaseNavigation
from knowledge.navigation_target import NavigationTarget
from knowledge.route import Route


@dataclass(slots=True)
class RouteNavigation(BaseNavigation):
    """
    Navigation strategy that follows a predefined route.
    """

    route: Route

    current_leg_index: int = 0

    def current_target(self) -> NavigationTarget | None:
        if self.completed():
            return None

        return self.route.legs[self.current_leg_index].end

    def advance(self) -> None:
        if not self.completed():
            self.current_leg_index += 1

    def completed(self) -> bool:
        return self.current_leg_index >= len(self.route)