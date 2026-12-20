"""
Daily flight plan of all fighter wings (비행단별 일일 비행계획).

The plan is prepared (generated, edited, saved / loaded) before the
day's simulation and confirmed; the training session then flies the
part of the day between its start and end time:

* sorties of the trainee WAO's bases become real departures that the
  trainee controls,
* sorties of the other wings that use a MOA of the trainee's board
  occupy that (shared) MOA at their planned time (other units),
* Sacheon: 52nd test group sorties (kind TEST, to the test area) and
  KT-1 VFR returns from Jungwon / Yecheon / Gwangju (kind KT1_RTB,
  single ship; take-off = touch-and-go at the deployment base).

Callsigns: formations use a letter ("FALCON A"), single ships a
number ("FALCON11").

Rules checked before the plan can be confirmed (errors):

* airborne interval: successive take-offs from one airfield at least
  2 min apart (a formation counts as one airborne; a KT-1 touch-and-go
  counts at its deployment base),
* take-off inside the flying window 07:00 - 21:30,
* callsigns unique over the day,
* planned MOA on the board of the base's WAO (test area for TEST),
  formation 1 - 4 (KT-1 single), mission 10 - 120 min,
* Sacheon plans only TEST and KT1_RTB sorties; KT-1 deploys only to
  Jungwon, Yecheon, Gwangju.

Warnings (allowed): two planned sorties in one MOA at the same time;
callsign not following the letter / number convention.

Times are local seconds of the day.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from functools import lru_cache

from knowledge.geodesy import distance_nm
import re

import userdata
from operations.data.korea_mcrc import (
    KT1_DEPLOY_BASES,
    SACHEON,
    TEST_AREAS,
    TEST_GROUP_AREA,
    WAO_MOA_POOLS,
    WAO_POSITIONS,
    build_airspace,
)

SCHEMA = "day-plan/1"
MIN_AIRBORNE_INTERVAL_S = 120.0
FLYING_DAY_START_S = 7 * 3600.0
FLYING_DAY_END_S = 21.5 * 3600.0
DEPARTURE_ALLOWANCE_S = 300.0       # take-off to TCA exit
PLANNING_SPEED_KT = 500.0       # fighter cruise (about M0.87)
MOA_BUFFER_S = 120.0
FIGHTER_TYPES = ["KF16", "F15K", "FA50", "F35A", "F5E", "F5F"]
KINDS = ("MOA", "TEST", "KT1_RTB")
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

WAO_OF_BASE: dict[str, str] = {
    base: position.identifier for position in WAO_POSITIONS for base in position.base_ids
}
ALL_BASES: list[str] = [base for position in WAO_POSITIONS for base in position.base_ids]


@lru_cache(maxsize=1)
def planning_airspace():
    """
    Bases and every MOA of all WAO boards (for planning times).
    """

    moas = sorted({m for pool in WAO_MOA_POOLS.values() for m in pool})
    tests = sorted({m for areas in TEST_AREAS.values() for m in areas})
    return build_airspace(moas, test_areas=tests)


def pool_of(base_id: str) -> list[str]:
    return list(WAO_MOA_POOLS.get(WAO_OF_BASE.get(base_id, ""), []))


def flight_s(from_base: str, to_base: str, speed_kt: float = 200.0) -> float:
    """Base-to-base flight time (KT-1 return: ~200 kt)."""
    airspace = planning_airspace()
    a, b = airspace.bases.get(from_base), airspace.bases.get(to_base)
    if a is None or b is None:
        return 0.0
    return distance_nm(a.location, b.location) / speed_kt * 3600.0


def transit_s(base_id: str, moa_id: str) -> float:
    airspace = planning_airspace()
    base = airspace.bases.get(base_id)
    moa = airspace.moas.get(moa_id)
    if base is None or moa is None:
        return DEPARTURE_ALLOWANCE_S
    return DEPARTURE_ALLOWANCE_S + distance_nm(base.location, moa.entry.location) / PLANNING_SPEED_KT * 3600.0


def fmt_hhmm(clock_s: float) -> str:
    clock_s %= 86400.0
    return f"{int(clock_s // 3600):02d}:{int(clock_s % 3600 // 60):02d}"


@dataclass(slots=True)
class PlannedSortie:
    entry_id: int
    callsign: str
    base_id: str
    aircraft_type: str
    formation_size: int
    takeoff_s: float
    planned_moa: str
    mission_s: float
    kind: str = "MOA"                  # MOA / TEST / KT1_RTB
    deploy_base: str | None = None     # KT1_RTB: where the return starts

    @property
    def dep_base(self) -> str:
        """Airfield of the take-off (KT-1 return: deployment base)."""
        return self.deploy_base if self.kind == "KT1_RTB" and self.deploy_base else self.base_id

    @property
    def entry_s(self) -> float:
        """Planned MOA / area entry, KT-1: arrival at Sacheon (local time)."""
        if self.kind == "KT1_RTB":
            return self.takeoff_s + flight_s(self.dep_base, self.base_id)
        return self.takeoff_s + transit_s(self.base_id, self.planned_moa)

    @property
    def end_s(self) -> float:
        if self.kind == "KT1_RTB":
            return self.entry_s
        return self.entry_s + self.mission_s

    @property
    def is_formation(self) -> bool:
        return self.formation_size > 1


@dataclass(slots=True)
class PlanIssue:
    level: str          # ERROR / WARN
    code: str           # SPACING WINDOW CALLSIGN MOA FORMATION MISSION MOA_OVERLAP
    entry_ids: tuple[int, ...]
    message: str


@dataclass(slots=True)
class DayPlan:
    entries: list[PlannedSortie] = field(default_factory=list)
    date: str = ""
    source: str = "AUTO"            # AUTO / EDITED / FILE
    difficulty: str = "NORMAL"
    seed: int = 0
    generation: dict = field(default_factory=dict)   # parameters of the auto plan
    confirmed: bool = False
    _next_id: int = 1

    def __post_init__(self) -> None:
        if not self.date:
            self.date = datetime.now().strftime("%Y-%m-%d")
        if self.entries:
            self._next_id = max(e.entry_id for e in self.entries) + 1

    # -- queries ---------------------------------------------------------

    def for_base(self, base_id: str) -> list[PlannedSortie]:
        """Sorties of a wing (KT-1 returns belong to Sacheon)."""
        return sorted((e for e in self.entries if e.base_id == base_id), key=lambda e: (e.takeoff_s, e.entry_id))

    def departures_from(self, airfield: str) -> list[PlannedSortie]:
        """Take-offs from an airfield (incl. KT-1 touch-and-go there)."""
        return sorted((e for e in self.entries if e.dep_base == airfield), key=lambda e: (e.takeoff_s, e.entry_id))

    def get(self, entry_id: int) -> PlannedSortie | None:
        return next((e for e in self.entries if e.entry_id == entry_id), None)

    def aircraft_count(self, base_id: str | None = None) -> int:
        return sum(e.formation_size for e in self.entries if base_id is None or e.base_id == base_id)

    # -- editing ---------------------------------------------------------

    def _edited(self) -> None:
        self.confirmed = False
        if self.source == "AUTO":
            self.source = "EDITED"

    def add(self, entry: PlannedSortie) -> PlannedSortie:
        entry.entry_id = self._next_id
        self._next_id += 1
        self.entries.append(entry)
        self._edited()
        return entry

    def remove(self, entry_id: int) -> None:
        self.entries = [e for e in self.entries if e.entry_id != entry_id]
        self._edited()

    def update(self, entry_id: int, **changes) -> None:
        entry = self.get(entry_id)
        if entry is None:
            raise KeyError(entry_id)
        for key, value in changes.items():
            setattr(entry, key, value)
        self._edited()

    def free_takeoff_slot(self, base_id: str, after_s: float, ignore_id: int | None = None) -> float | None:
        """
        Earliest take-off at or after `after_s` that keeps 2 min to
        every other take-off of the base (None: no slot left today).
        """

        times = sorted(e.takeoff_s for e in self.entries if e.dep_base == base_id and e.entry_id != ignore_id)
        t = max(after_s, FLYING_DAY_START_S)
        for other in times:
            if other + MIN_AIRBORNE_INTERVAL_S <= t:
                continue
            if other - MIN_AIRBORNE_INTERVAL_S >= t:
                break
            t = other + MIN_AIRBORNE_INTERVAL_S
        return t if t < FLYING_DAY_END_S else None

    def enforce_spacing(self, base_id: str | None = None) -> int:
        """
        Push take-offs later until every base keeps the 2 min airborne
        interval. Returns the number of sorties moved.
        """

        moved = 0
        for base in ([base_id] if base_id else ALL_BASES):
            previous = None
            for entry in self.departures_from(base):
                if previous is not None and entry.takeoff_s < previous + MIN_AIRBORNE_INTERVAL_S:
                    entry.takeoff_s = previous + MIN_AIRBORNE_INTERVAL_S
                    moved += 1
                previous = entry.takeoff_s
        if moved:
            self._edited()
        return moved

    def unique_callsign(self, prefix: str, formation: bool = False) -> str:
        """
        Next free callsign: formations take a letter ("FALCON A"),
        single ships a number ("FALCON11").
        """

        used = {e.callsign for e in self.entries}
        if formation:
            for letter in LETTERS:
                name = f"{prefix} {letter}"
                if name not in used:
                    return name
            for a in LETTERS:
                for b in LETTERS:
                    if f"{prefix} {a}{b}" not in used:
                        return f"{prefix} {a}{b}"
        for number in range(11, 100):
            if number % 10 == 0:
                continue
            name = f"{prefix}{number}"
            if name not in used:
                return name
        n = 100
        while f"{prefix}{n}" in used:
            n += 1
        return f"{prefix}{n}"

    @staticmethod
    def callsign_prefix(callsign: str) -> str:
        return re.split(r"[\s\d]", callsign.strip(), maxsplit=1)[0] or callsign.strip()

    @staticmethod
    def callsign_style_ok(entry: "PlannedSortie") -> bool:
        if entry.is_formation:
            return re.fullmatch(r"[A-Z]+ [A-Z]{1,2}", entry.callsign) is not None
        return re.fullmatch(r"[A-Z]+\d{2,3}", entry.callsign) is not None

    # -- validation ------------------------------------------------------

    def validate(self) -> list[PlanIssue]:
        issues: list[PlanIssue] = []
        for base in {e.dep_base for e in self.entries}:
            entries = self.departures_from(base)
            for a, b in zip(entries, entries[1:]):
                gap = b.takeoff_s - a.takeoff_s
                if gap < MIN_AIRBORNE_INTERVAL_S:
                    issues.append(PlanIssue(
                        "ERROR", "SPACING", (a.entry_id, b.entry_id),
                        f"{a.callsign} / {b.callsign}: 에어본 간격 {gap / 60:.1f}분 < 2분",
                    ))
        seen: dict[str, int] = {}
        for e in self.entries:
            if not (FLYING_DAY_START_S <= e.takeoff_s < FLYING_DAY_END_S):
                issues.append(PlanIssue("ERROR", "WINDOW", (e.entry_id,),
                                        f"{e.callsign}: 이륙 {fmt_hhmm(e.takeoff_s)} - 비행시간(07:00-21:30) 밖"))
            if e.callsign in seen:
                issues.append(PlanIssue("ERROR", "CALLSIGN", (seen[e.callsign], e.entry_id),
                                        f"호출부호 {e.callsign} 중복"))
            seen.setdefault(e.callsign, e.entry_id)
            if not e.callsign.strip():
                issues.append(PlanIssue("ERROR", "CALLSIGN", (e.entry_id,), "호출부호 없음"))
            if e.base_id not in WAO_OF_BASE:
                issues.append(PlanIssue("ERROR", "MOA", (e.entry_id,), f"{e.callsign}: 알 수 없는 기지 {e.base_id}"))
            elif e.kind not in KINDS or (e.base_id == SACHEON) != (e.kind in ("TEST", "KT1_RTB")):
                issues.append(PlanIssue("ERROR", "KIND", (e.entry_id,),
                                        f"{e.callsign}: 사천은 52전대 시험비행·KT-1 복귀만, 다른 비행단은 MOA 쏘티만"))
            elif e.kind == "KT1_RTB":
                if e.deploy_base not in KT1_DEPLOY_BASES:
                    issues.append(PlanIssue("ERROR", "DEPLOY", (e.entry_id,),
                                            f"{e.callsign}: KT-1 전개지는 중원·예천·광주만"))
                if e.formation_size != 1:
                    issues.append(PlanIssue("ERROR", "FORMATION", (e.entry_id,), f"{e.callsign}: KT-1 복귀는 단기"))
            elif e.kind == "TEST":
                if e.planned_moa != TEST_GROUP_AREA:
                    issues.append(PlanIssue("ERROR", "MOA", (e.entry_id,),
                                            f"{e.callsign}: 52전대 시험비행은 {TEST_GROUP_AREA}"))
            elif e.planned_moa not in pool_of(e.base_id):
                issues.append(PlanIssue("ERROR", "MOA", (e.entry_id,),
                                        f"{e.callsign}: {e.planned_moa}은(는) {WAO_OF_BASE[e.base_id]} 현황판에 없음"))
            if not 1 <= e.formation_size <= 4:
                issues.append(PlanIssue("ERROR", "FORMATION", (e.entry_id,), f"{e.callsign}: 편대 {e.formation_size}기 (1-4기)"))
            if e.kind != "KT1_RTB" and not 600.0 <= e.mission_s <= 7200.0:
                issues.append(PlanIssue("ERROR", "MISSION", (e.entry_id,),
                                        f"{e.callsign}: 임무 {e.mission_s / 60:.0f}분 (10-120분)"))
        for e in self.entries:
            if e.callsign.strip() and not self.callsign_style_ok(e):
                style = "편조는 알파벳 (예: FALCON A)" if e.is_formation else "단기는 숫자 (예: FALCON11)"
                issues.append(PlanIssue("WARN", "CALLSIGN_STYLE", (e.entry_id,), f"{e.callsign}: {style}"))
        by_moa: dict[str, list[PlannedSortie]] = {}
        for e in self.entries:
            if e.kind != "KT1_RTB":
                by_moa.setdefault(e.planned_moa, []).append(e)
        for moa_id, entries in by_moa.items():
            entries.sort(key=lambda e: e.entry_s)
            for i, a in enumerate(entries):
                for b in entries[i + 1:]:
                    if b.entry_s >= a.end_s:
                        break
                    issues.append(PlanIssue(
                        "WARN", "MOA_OVERLAP", (a.entry_id, b.entry_id),
                        f"{moa_id} 중복: {a.callsign} {fmt_hhmm(a.entry_s)}-{fmt_hhmm(a.end_s)} / "
                        f"{b.callsign} {fmt_hhmm(b.entry_s)}-{fmt_hhmm(b.end_s)}",
                    ))
        return issues

    def errors(self) -> list[PlanIssue]:
        return [i for i in self.validate() if i.level == "ERROR"]

    def confirm(self) -> list[PlanIssue]:
        errors = self.errors()
        self.confirmed = not errors
        return errors

    # -- persistence -----------------------------------------------------

    def to_dict(self) -> dict:
        return {
            "schema": SCHEMA,
            "date": self.date,
            "source": self.source,
            "difficulty": self.difficulty,
            "seed": self.seed,
            "generation": self.generation,
            "confirmed": self.confirmed,
            "entries": [
                {**asdict(e), "takeoff": fmt_hhmm(e.takeoff_s) + f":{int(e.takeoff_s) % 60:02d}"}
                for e in sorted(self.entries, key=lambda e: (e.base_id, e.takeoff_s))
            ],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DayPlan":
        if data.get("schema") != SCHEMA:
            raise ValueError(f"not a {SCHEMA} file")
        entries = [
            PlannedSortie(
                entry_id=int(e["entry_id"]), callsign=str(e["callsign"]), base_id=str(e["base_id"]),
                aircraft_type=str(e["aircraft_type"]), formation_size=int(e["formation_size"]),
                takeoff_s=float(e["takeoff_s"]), planned_moa=str(e.get("planned_moa") or ""),
                mission_s=float(e.get("mission_s") or 0.0),
                kind=str(e.get("kind") or "MOA"), deploy_base=e.get("deploy_base"),
            )
            for e in data.get("entries", [])
        ]
        return cls(
            entries=entries, date=data.get("date", ""), source="FILE",
            difficulty=data.get("difficulty", "NORMAL"), seed=int(data.get("seed", 0)),
            generation=dict(data.get("generation") or {}), confirmed=bool(data.get("confirmed", False)),
        )

    def save(self, path: str) -> str:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(self.to_dict(), handle, ensure_ascii=False, indent=1)
        return path

    @classmethod
    def load(cls, path: str) -> "DayPlan":
        with open(path, encoding="utf-8") as handle:
            return cls.from_dict(json.load(handle))


PLAN_DIR = "plans"


def plan_dir() -> str:
    """Where day plans are saved and listed: plans/ in the source tree, the app's own folder in the desktop app."""
    return userdata.location("plans", PLAN_DIR)


def list_plan_files(directory: str | None = None, limit: int = 12) -> list[str]:
    directory = plan_dir() if directory is None else directory
    if not os.path.isdir(directory):
        return []
    files = [os.path.join(directory, f) for f in os.listdir(directory) if f.endswith(".json")]
    return sorted(files, key=os.path.getmtime, reverse=True)[:limit]
