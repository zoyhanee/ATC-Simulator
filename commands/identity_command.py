from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar
from uuid import UUID

from commands.base_command import BaseCommand
from knowledge.identity import IDENTITIES
from runtime.world import World

AUTO = "AUTO"


@dataclass(slots=True)
class SetIdentityCommand(BaseCommand):
    """
    Set the identification (ID) of a track (F, J, C, R, P, H, S, U,
    I, A, T, N, K). Any MCRC position may identify any track.

    code "AUTO" hands a civil track back to the automatic ADIZ-based
    identification (KADIZ -> F, JADIZ -> J, CADIZ -> C).
    """

    aircraft_id: UUID
    code: str
    issuer: str | None = None

    requires_authority: ClassVar[bool] = False

    def validate(self, world: World) -> None:
        self.require_aircraft(world)
        if self.code.upper() != AUTO and self.code.upper() not in IDENTITIES:
            raise ValueError(f"Unknown identity code {self.code}.")
        if world.operations is None:
            raise ValueError("No operational context.")

    def execute(self, world: World) -> None:
        if self.code.upper() == AUTO:
            world.operations.clear_manual_identity(world, self.aircraft_id, self.issuer)
            return
        world.operations.set_identity(world, self.aircraft_id, self.code.upper(), self.issuer)
