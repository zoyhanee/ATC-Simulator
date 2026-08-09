from __future__ import annotations

from conflict.conflict_result import ConflictResult
from conflict.separation_checker import SeparationChecker
from knowledge.aircraft import Aircraft
from runtime.world import World


class ConflictDetector:
    """
    Detects separation conflicts between aircraft in the world.
    """

    def __init__(
        self,
        checker: SeparationChecker | None = None,
    ) -> None:
        self.checker = checker or SeparationChecker()

    def detect(
        self,
        world: World,
    ) -> list[ConflictResult]:
        aircraft = [
            entity
            for entity in world.entities.values()
            if isinstance(entity, Aircraft)
        ]

        conflicts: list[ConflictResult] = []

        for index, first in enumerate(aircraft):
            for second in aircraft[index + 1:]:
                separation = self.checker.check(
                    first=first.state,
                    first_rules=first.flight_rules,
                    second=second.state,
                    second_rules=second.flight_rules,
                )

                if separation.is_separated:
                    continue

                conflicts.append(
                    ConflictResult(
                        first_aircraft_id=first.id,
                        second_aircraft_id=second.id,
                        separation=separation,
                    )
                )

        return conflicts