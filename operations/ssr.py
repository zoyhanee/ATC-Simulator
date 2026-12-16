"""
SSR (Mode 3/A) code allocation - flight-plan side, operational core
(phase 0-3, docs/architecture/21_phase0_engine_split.md 5.3).

Every planned flight gets a discrete four-digit octal code before it is
active; the transponder of the (simulated) aircraft replies with it and
the core correlates its system tracks with the flight plans by the code.

Blocks (ASSUMED, not an official allocation):

    military sorties   4001 - 4777 (octal)
    civil flights      2001 - 3777 (octal)

The special codes (0000, 1200, 2000, 7000, 7500, 7600, 7700) are never
given. Codes are stored as the integer value of the octal digits
(interfaces/atc.idl: "8진 코드를 정수로"): 4021(8) -> 0o4021.

In training the simulator plays the flight-planning side: it allocates
the codes of its plan (sim.exercise_script) and files a plan added
later (an encounter) with its code; the core takes that code
(`adopt`, operations.flight_plans; user's choice 2026-12-16). Both
allocate the session's plan in the same order, so their codes agree.
"""

from __future__ import annotations

from dataclasses import dataclass, field

MILITARY_BLOCK = (0o4001, 0o4777)
CIVIL_BLOCK = (0o2001, 0o3777)
SPECIAL = {0o0000, 0o1200, 0o2000, 0o7000, 0o7500, 0o7600, 0o7700}


def fmt_code(code: int | None) -> str:
    """4021 style text of a code."""
    return "----" if code is None else f"{code:04o}"


@dataclass
class SsrCodes:
    by_callsign: dict = field(default_factory=dict)     # callsign -> code
    by_code: dict = field(default_factory=dict)         # code -> callsign
    _next: dict = field(default_factory=dict)           # block -> next candidate

    def clear(self) -> None:
        self.by_callsign.clear()
        self.by_code.clear()
        self._next.clear()

    def assign(self, callsign: str, military: bool) -> int:
        """The flight's code, allocated on first request (deterministic order)."""
        code = self.by_callsign.get(callsign)
        if code is not None:
            return code
        block = MILITARY_BLOCK if military else CIVIL_BLOCK
        low, high = block
        candidate = self._next.get(block, low)
        for _ in range(high - low + 1):
            if candidate > high:
                candidate = low
            if candidate not in SPECIAL and candidate not in self.by_code:
                break
            candidate += 1
        else:
            raise RuntimeError("SSR code block exhausted")
        self._next[block] = candidate + 1
        self.by_callsign[callsign] = candidate
        self.by_code[candidate] = callsign
        return candidate

    def adopt(self, callsign: str, code: int, military: bool) -> bool:
        """
        Take the code a flight plan was filed with (the flight-planning
        side allocated it); False, and nothing recorded, when the code is
        not one of the flight's block, the flight already has another
        code or the code is another flight's.
        """
        low, high = MILITARY_BLOCK if military else CIVIL_BLOCK
        if not low <= code <= high or code in SPECIAL:
            return False
        if self.by_callsign.get(callsign, code) != code or self.by_code.get(code, callsign) != callsign:
            return False
        self.by_callsign[callsign] = code
        self.by_code[code] = callsign
        return True

    def code_of(self, callsign: str) -> int | None:
        return self.by_callsign.get(callsign)
