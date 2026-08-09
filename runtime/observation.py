from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from knowledge.aircraft_state import AircraftState


@dataclass(frozen=True, slots=True)
class Observation:
    """
    Read-only observation of the simulation state.
    """

    tick: int

    aircraft_states: dict[UUID, AircraftState] = field(
        default_factory=dict,
    )