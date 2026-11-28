from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4

from knowledge.aircraft_category import AircraftCategory
from knowledge.aircraft_performance import (
    AircraftPerformance,
    get_performance,
)
from knowledge.aircraft_state import AircraftState
from knowledge.base_entity import BaseEntity
from knowledge.flight_plan import FlightPlan
from knowledge.flight_rules import FlightRules
from knowledge.nav_mode import NavMode
from knowledge.navigation import BaseNavigation


@dataclass(slots=True, init=False)
class Aircraft(BaseEntity):
    """
    An aircraft (or a formation flying as a single track).

    The Aircraft entity has identity and static configuration only.
    Its dynamic flight data (AircraftState) is owned by the World:
    once the aircraft is added to a World, `aircraft.state` reads and
    writes WorldState.entity_states[aircraft.id] (ontology 03 §10).
    An aircraft outside any world keeps a detached state (creation,
    tests, after removal).
    """

    callsign: str = ""

    flight_rules: FlightRules = FlightRules.IFR

    flight_plan: FlightPlan | None = None

    navigation: BaseNavigation | None = None

    aircraft_type: str = ""

    category: AircraftCategory = AircraftCategory.CIVIL

    formation_size: int = 1

    nav_mode: NavMode = NavMode.LNAV

    # Active holding pattern (navigation.holding.HoldingPattern)
    holding: Any | None = None

    # state owner (runtime.world_state.WorldState) / detached state
    _owner: Any | None = field(default=None, repr=False, compare=False)
    _detached: AircraftState | None = field(default=None, repr=False, compare=False)

    def __init__(
        self,
        id: UUID | None = None,
        name: str = "",
        metadata: dict[str, Any] | None = None,
        callsign: str = "",
        flight_rules: FlightRules = FlightRules.IFR,
        flight_plan: FlightPlan | None = None,
        navigation: BaseNavigation | None = None,
        state: AircraftState | None = None,
        aircraft_type: str = "",
        category: AircraftCategory = AircraftCategory.CIVIL,
        formation_size: int = 1,
        nav_mode: NavMode = NavMode.LNAV,
        holding: Any | None = None,
    ) -> None:
        self.id = id if id is not None else uuid4()
        self.name = name
        self.metadata = metadata if metadata is not None else {}
        self.callsign = callsign
        self.flight_rules = flight_rules
        self.flight_plan = flight_plan
        self.navigation = navigation
        self.aircraft_type = aircraft_type
        self.category = category
        self.formation_size = formation_size
        self.nav_mode = nav_mode
        self.holding = holding
        self._owner = None
        self._detached = state if state is not None else AircraftState()

    @property
    def state(self) -> AircraftState:
        if self._owner is not None:
            return self._owner.entity_states[self.id]
        return self._detached

    @state.setter
    def state(self, value: AircraftState) -> None:
        if self._owner is not None:
            self._owner.entity_states[self.id] = value
        else:
            self._detached = value

    def attach_state(self, owner) -> None:
        """Hand the state over to a WorldState (World.add_entity)."""
        owner.entity_states[self.id] = self.state
        self._owner = owner
        self._detached = None

    def detach_state(self) -> None:
        """Take a copy of the state back (World.remove_entity)."""
        if self._owner is not None:
            self._detached = self._owner.entity_states.pop(self.id, self._detached)
            self._owner = None

    @property
    def performance(self) -> AircraftPerformance:
        return get_performance(self.aircraft_type)
