from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from uuid import UUID


class SortieStatus(str, Enum):
    SCHEDULED = "SCHEDULED"
    DEPARTURE = "DEPARTURE"          # airborne, owned by base departure
    WAO = "WAO"                      # owned by the WAO
    WEAPONS_CONTROL = "WEAPONS_CONTROL"  # handed to 항공통제사 / test area
    HANDED_OFF = "HANDED_OFF"        # transit: passed on by the WAO
    COMPLETE = "COMPLETE"


@dataclass(slots=True)
class Sortie:
    """
    One planned sortie (편조) from the flight schedule.

    Times are simulation seconds.
    """

    callsign: str
    base_id: str
    aircraft_type: str
    formation_size: int
    planned_moa: str
    takeoff_time: float
    mission_duration_s: float
    assigned_moa: str = ""
    status: SortieStatus = SortieStatus.SCHEDULED
    aircraft_id: UUID | None = None
    # Background sorties already in a MOA at scenario start
    initial_moa_occupant: bool = False
    occupant_release_time: float | None = None
    # Mission overrun: the weapons controller reports `overrun_s`
    # extra minutes in the MOA `overrun_notice_s` before the planned
    # release (plan disruption -> hold / reassign for the next sortie)
    overrun_s: float = 0.0
    overrun_notice_s: float = 300.0
    # the core's record of a reported extension (CO_MOA_DELAY for the
    # occupant, scripted or day-plan): the release time before the first one
    overrun_reported: bool = False
    overrun_from: float | None = None
    # MOA: fighter sortie to a MOA (weapons controller)
    # TEST: test flight to a test area (control ends at the area)
    # TRANSIT: flight to `destination_base`, handed along
    #          `handoff_chain` (e.g. WAO5 -> WAO6 -> APP-SACHEON)
    kind: str = "MOA"
    destination_base: str | None = None
    handoff_chain: list[str] = field(default_factory=list)
    history: list[str] = field(default_factory=list)
    # CDCM (operations.cdcm): expected mission symbol (I / A) assessed
    # when airborne, and the symbol set by the responsible WAO
    airborne_time: float | None = None
    cdcm_expected: str | None = None
    cdcm_margin_min: float | None = None
    cdcm_reason: str = ""
    cdcm_code: str | None = None
    cdcm_time: float | None = None
    cdcm_by: str | None = None
    cdcm_overdue_reported: bool = False

    def __post_init__(self) -> None:
        if not self.assigned_moa:
            self.assigned_moa = self.planned_moa
