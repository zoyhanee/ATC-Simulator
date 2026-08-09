from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from conflict.separation_checker import SeparationResult


@dataclass(frozen=True)
class ConflictResult:
    first_aircraft_id: UUID
    second_aircraft_id: UUID
    separation: SeparationResult