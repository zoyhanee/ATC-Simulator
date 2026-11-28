"""
Flight (ontology 01: Logical Entity).

A Flight is the operational instance of a planned flight - the thing a
controller controls - and is distinct from the Aircraft it operates
(the physical track with performance and kinematic state):

    Flight FALCON A  --operates-->  Aircraft (KF16 x2)

The Flight carries the callsign, the plan it comes from (a day-plan
sortie or a civil flight), origin / destination, the mission area and
its lifecycle phase. Aircraft.callsign remains as the radar label of
the track (the Flight's callsign).

WAO lifecycle (ontology 01 §6, WAO domain):

    SCHEDULED -> DEPARTURE -> ENROUTE (WAO control) [-> HOLDING]
              -> MISSION (handed to weapons control / test area)
              |  RECOVERY (transit: handed to the next WAO / approach)
              -> COMPLETED
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from uuid import UUID


class FlightPhase(str, Enum):
    SCHEDULED = "SCHEDULED"
    DEPARTURE = "DEPARTURE"
    ENROUTE = "ENROUTE"
    HOLDING = "HOLDING"
    MISSION = "MISSION"
    RECOVERY = "RECOVERY"
    COMPLETED = "COMPLETED"


class FlightKind(str, Enum):
    SORTIE = "SORTIE"        # military sortie from the day flight plan
    CIVIL = "CIVIL"          # scenario civil (GAT) flight
    LIVE = "LIVE"            # real ADS-B track


@dataclass(slots=True)
class Flight:
    callsign: str
    kind: FlightKind
    aircraft_id: UUID | None = None
    aircraft_type: str = ""
    formation_size: int = 1
    origin: str | None = None
    destination: str | None = None
    mission_area: str | None = None
    sortie_kind: str | None = None       # MOA / TEST / TRANSIT
    planned_time: float | None = None    # take-off / spawn (sim s)
    phase: FlightPhase = FlightPhase.SCHEDULED
    phase_history: list = field(default_factory=list)   # (phase, tick)
    # the plan entry (operations.sortie.Sortie / CivilFlight)
    plan: Any = field(default=None, repr=False, compare=False)

    @property
    def entity_id(self) -> str:
        return f"Flight:{self.callsign}"

    def set_phase(self, phase: FlightPhase, tick: int) -> bool:
        if phase is self.phase and self.phase_history:
            return False
        self.phase = phase
        self.phase_history.append((phase.value, tick))
        return True

    def to_record(self) -> dict[str, Any]:
        return {
            "id": self.entity_id,
            "callsign": self.callsign,
            "kind": self.kind.value,
            "aircraft": None if self.aircraft_id is None else f"Aircraft:{self.aircraft_id}",
            "type": self.aircraft_type,
            "formation": self.formation_size,
            "origin": self.origin,
            "destination": self.destination,
            "mission_area": self.mission_area,
            "sortie_kind": self.sortie_kind,
            "phase": self.phase.value,
        }
