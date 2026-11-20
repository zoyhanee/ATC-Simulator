from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from knowledge.aircraft_state import AircraftState


@dataclass(frozen=True, slots=True)
class Observation:
    """
    Read-only observation of the simulation state, as presented to
    a controller (human console or AI agent).

    tracks      : per-track data block info (operations.TrackInfo)
    moa_status  : MOA occupancy board snapshot (operations.MOAStatus)
    alerts      : predicted conflicts (conflict.prediction)
    losses      : current losses of separation (conflict results)
    """

    tick: int

    aircraft_states: dict[UUID, AircraftState] = field(
        default_factory=dict,
    )

    time: float = 0.0

    position: str | None = None

    tracks: dict[UUID, Any] = field(default_factory=dict)

    moa_status: dict[str, Any] = field(default_factory=dict)

    alerts: list[Any] = field(default_factory=list)

    losses: list[Any] = field(default_factory=list)
