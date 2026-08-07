from __future__ import annotations

from abc import ABC, abstractmethod

from knowledge.navigation_target import NavigationTarget


class BaseNavigation(ABC):
    """
    Abstract base class for navigation strategies.

    A navigation strategy determines where an aircraft
    should fly next, independent of the flight rules
    (IFR, VFR, Autonomous, etc.).
    """

    @abstractmethod
    def current_target(self) -> NavigationTarget | None:
        """
        Return the current navigation target.
        """
        raise NotImplementedError

    @abstractmethod
    def advance(self) -> None:
        """
        Advance to the next navigation target.
        """
        raise NotImplementedError

    @abstractmethod
    def completed(self) -> bool:
        """
        Return True if navigation has completed.
        """
        raise NotImplementedError