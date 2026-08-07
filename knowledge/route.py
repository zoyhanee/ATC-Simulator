from __future__ import annotations

from dataclasses import dataclass, field

from knowledge.route_leg import RouteLeg


@dataclass(slots=True)
class Route:
    """
    Represents an ordered sequence of route legs.
    """

    legs: list[RouteLeg] = field(default_factory=list)

    def add_leg(self, leg: RouteLeg) -> None:
        """
        Append a route leg.
        """
        self.legs.append(leg)

    def clear(self) -> None:
        """
        Remove all route legs.
        """
        self.legs.clear()

    def __len__(self) -> int:
        return len(self.legs)

    def __iter__(self):
        return iter(self.legs)