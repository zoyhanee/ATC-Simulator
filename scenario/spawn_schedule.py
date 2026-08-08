from __future__ import annotations

from dataclasses import dataclass

from knowledge.aircraft import Aircraft


@dataclass(slots=True)
class SpawnSchedule:
    """
    Defines when an aircraft should appear in the simulation.
    """

    spawn_time: float

    aircraft: Aircraft