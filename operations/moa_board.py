from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class MOAStatus:
    """
    Snapshot of one MOA on the shared occupancy board.
    Times are simulation seconds.
    """

    moa_id: str
    active: bool
    occupant: str | None
    expected_release_time: float | None
    reserved_by: list[str]

    def free_time_for(self, callsign: str, now: float) -> float:
        """
        Earliest time the MOA can be entered by `callsign`.
        """

        if self.occupant is None or self.occupant == callsign:
            return now

        if self.expected_release_time is None:
            return float("inf")

        return max(now, self.expected_release_time)

    def reserved_by_other(self, callsign: str) -> bool:
        return any(other != callsign for other in self.reserved_by)


@dataclass(slots=True)
class _Entry:
    active: bool = True
    occupant: str | None = None
    release_time: float | None = None
    reserved_by: list[str] = field(default_factory=list)


class MOABoard:
    """
    Shared MOA occupancy board (one per MCRC).

    occupant     : sortie currently using the MOA
    release_time : expected end of the occupant's mission
    reserved_by  : sorties assigned to the MOA and inbound to it
                   (planned or reassigned). First come, first served.
    """

    def __init__(self, moa_ids: list[str]) -> None:
        self._entries: dict[str, _Entry] = {
            moa_id: _Entry() for moa_id in moa_ids
        }

    def moa_ids(self) -> list[str]:
        return list(self._entries)

    def status(self, moa_id: str) -> MOAStatus:
        entry = self._entries[moa_id]
        return MOAStatus(
            moa_id=moa_id,
            active=entry.active,
            occupant=entry.occupant,
            expected_release_time=entry.release_time,
            reserved_by=list(entry.reserved_by),
        )

    def snapshot(self) -> dict[str, MOAStatus]:
        return {moa_id: self.status(moa_id) for moa_id in self._entries}

    def set_active(self, moa_id: str, active: bool) -> None:
        self._entries[moa_id].active = active

    def occupy(self, moa_id: str, callsign: str, release_time: float) -> None:
        entry = self._entries[moa_id]
        entry.occupant = callsign
        entry.release_time = release_time
        if callsign in entry.reserved_by:
            entry.reserved_by.remove(callsign)

    def delay(self, moa_id: str, new_release_time: float) -> None:
        self._entries[moa_id].release_time = new_release_time

    def release(self, moa_id: str) -> str | None:
        entry = self._entries[moa_id]
        occupant = entry.occupant
        entry.occupant = None
        entry.release_time = None
        return occupant

    def reserve(self, moa_id: str, callsign: str) -> None:
        """
        Reserve a MOA for an inbound sortie, dropping any other
        reservation held by the same sortie.
        """

        self.cancel_reservation(callsign)
        entry = self._entries[moa_id]
        if callsign not in entry.reserved_by:
            entry.reserved_by.append(callsign)

    def cancel_reservation(self, callsign: str) -> None:
        for entry in self._entries.values():
            if callsign in entry.reserved_by:
                entry.reserved_by.remove(callsign)

    def can_enter(self, moa_id: str, callsign: str) -> bool:
        entry = self._entries[moa_id]
        if not entry.active:
            return False
        return entry.occupant is None or entry.occupant == callsign
