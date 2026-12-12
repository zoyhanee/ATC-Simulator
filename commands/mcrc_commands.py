from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar
from uuid import UUID

from commands.base_command import BaseCommand
from runtime.world import World


def _operations(world: World):
    operations = world.operations
    if operations is None:
        raise ValueError("No operational context (MCRC scenario) loaded.")
    return operations


@dataclass(slots=True)
class AcceptHandoffCommand(BaseCommand):
    """
    Accept a hand-off offered to the issuer position.
    """

    aircraft_id: UUID
    issuer: str | None = None

    requires_authority: ClassVar[bool] = False

    def validate(self, world: World) -> None:
        self.require_aircraft(world)
        operations = _operations(world)
        if operations.handoff.offered_to(self.aircraft_id) != self.issuer:
            raise PermissionError("No hand-off offered to this position.")

    def execute(self, world: World) -> None:
        _operations(world).accept_handoff(world, self.aircraft_id, self.issuer)


@dataclass(slots=True)
class OfferHandoffCommand(BaseCommand):
    """
    Offer a hand-off to another position (e.g. a weapons controller).
    """

    aircraft_id: UUID
    to_position: str
    issuer: str | None = None

    def validate(self, world: World) -> None:
        self.require_aircraft(world)
        operations = _operations(world)
        if operations.handoff.owner(self.aircraft_id) != self.issuer:
            raise PermissionError("Issuer does not own the aircraft.")
        if operations.handoff.offered_to(self.aircraft_id) is not None:
            raise ValueError("A hand-off is already pending.")

    def execute(self, world: World) -> None:
        _operations(world).offer_handoff(
            world, self.aircraft_id, self.issuer, self.to_position
        )


@dataclass(slots=True)
class ReassignMOACommand(BaseCommand):
    """
    Reassign the sortie to another MOA (no approval required).
    The new routing (DirectTo) is issued separately.
    """

    aircraft_id: UUID
    moa_id: str
    reason: str = ""
    expected_wait_s: float | None = None
    issuer: str | None = None

    def validate(self, world: World) -> None:
        self.require_aircraft(world)
        operations = _operations(world)
        moa = operations.airspace.moas.get(self.moa_id)
        if moa is None:
            raise ValueError(f"Unknown MOA {self.moa_id}.")
        if not operations.board.status(self.moa_id).active:
            raise ValueError(f"{self.moa_id} is not active.")
        sortie = operations.sortie_for(self.aircraft_id)
        if sortie is None:
            raise ValueError("Aircraft has no sortie.")
        if sortie.assigned_moa == self.moa_id:
            raise ValueError("Sortie is already assigned to this MOA.")

    def execute(self, world: World) -> None:
        _operations(world).reassign_moa(
            world,
            self.aircraft_id,
            self.moa_id,
            self.issuer,
            self.reason,
            self.expected_wait_s,
        )


def _commit_authority(operations, aircraft_id: UUID, issuer: str | None) -> None:
    sortie = operations.sortie_for(aircraft_id)
    if sortie is None:
        raise ValueError("Commit: not a sortie of the flight plan.")
    if issuer not in (operations.cdcm_responsible(sortie), operations.handoff.owner(aircraft_id)):
        raise PermissionError("Commit: only the responsible WAO or the controlling position.")


@dataclass(slots=True)
class CommitCommand(BaseCommand):
    """
    Commit a divert-capable asset (CDCM symbol I) against a target
    track (e.g. an unknown / ADIZ violator). Recorded and displayed;
    the asset keeps its current clearance.
    """

    aircraft_id: UUID
    target_id: UUID | str
    issuer: str | None = None

    requires_authority: ClassVar[bool] = False

    def _target(self) -> UUID:
        return self.target_id if isinstance(self.target_id, UUID) else UUID(str(self.target_id))

    def validate(self, world: World) -> None:
        self.require_aircraft(world)
        operations = _operations(world)
        _commit_authority(operations, self.aircraft_id, self.issuer)
        if operations.identity_of(self.aircraft_id) != "I":
            raise ValueError("Commit: only a divert-capable asset (CDCM I).")
        target = self._target()
        if target == self.aircraft_id or not world.has_entity(target):
            raise ValueError("Commit: unknown target track.")

    def execute(self, world: World) -> None:
        _operations(world).commit(world, self.aircraft_id, self._target(), self.issuer)


@dataclass(slots=True)
class CancelCommitCommand(BaseCommand):
    """Cancel the commit of an asset."""

    aircraft_id: UUID
    issuer: str | None = None

    requires_authority: ClassVar[bool] = False

    def validate(self, world: World) -> None:
        self.require_aircraft(world)
        operations = _operations(world)
        _commit_authority(operations, self.aircraft_id, self.issuer)
        if self.aircraft_id not in operations.commits:
            raise ValueError("Commit: the asset is not committed.")

    def execute(self, world: World) -> None:
        _operations(world).cancel_commit(world, self.aircraft_id, self.issuer)
