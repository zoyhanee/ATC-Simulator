from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import fields, is_dataclass
from enum import Enum
from typing import Any, ClassVar
from uuid import UUID

from knowledge.aircraft import Aircraft
from runtime.world import World


class BaseCommand(ABC):
    """
    Base class for all controller commands.

    A command expresses controller intent. Executing a command
    changes cleared/selected targets (or ownership); it never
    teleports the aircraft state.
    """

    aircraft_id: UUID

    issuer: str | None = None

    # Whether the issuer must own the aircraft (control authority).
    requires_authority: ClassVar[bool] = True

    @property
    def command_type(self) -> str:
        return self.__class__.__name__

    def parameters(self) -> dict[str, Any]:
        """
        Return serialisable command parameters (for logs/datasets).
        """

        if not is_dataclass(self):
            return {}

        params: dict[str, Any] = {}

        for item in fields(self):
            if item.name in ("aircraft_id", "issuer"):
                continue
            params[item.name] = _serialise(getattr(self, item.name))

        return params

    def get_aircraft(
        self,
        world: World,
    ) -> Aircraft | None:
        entity = world.get_entity(
            self.aircraft_id,
        )

        if not isinstance(entity, Aircraft):
            return None

        return entity

    def require_aircraft(
        self,
        world: World,
    ) -> Aircraft:
        entity = world.get_entity(
            self.aircraft_id,
        )

        if entity is None:
            raise ValueError(
                "Aircraft does not exist."
            )

        if not isinstance(entity, Aircraft):
            raise ValueError(
                "Command target is not an aircraft."
            )

        return entity

    def require_flight(self, world: World):
        """
        The flight as the core knows it (commands.flight_view): from the
        core's data for a flight it manages. With no operational core
        (engine unit tests) the simulated aircraft stands in (truth
        bridge T8); with one, a flight the core does not manage does not
        exist for a command (phase 0-6b1).

        :raises ValueError: when there is no such aircraft
        """

        from commands.flight_view import FlightView

        operations = world.operations
        if operations is not None:
            view = operations.flight_view(self.aircraft_id)
            if view is None:
                raise ValueError("Aircraft does not exist.")
            return view
        return FlightView.of_aircraft(self.require_aircraft(world))

    @abstractmethod
    def validate(
        self,
        world: World,
    ) -> None:
        """
        Validate the command before execution.
        """

    @abstractmethod
    def execute(
        self,
        world: World,
    ) -> None:
        """
        Execute the command against the world.
        """


def _serialise(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, UUID):
        return str(value)
    identifier = getattr(value, "identifier", None)
    location = getattr(value, "location", None)
    if identifier and location is not None:
        # fix: enough to rebuild it (replay)
        return {
            "identifier": identifier,
            "lat": round(location.latitude, 6),
            "lon": round(location.longitude, 6),
        }
    if identifier:
        return identifier
    return str(value)
