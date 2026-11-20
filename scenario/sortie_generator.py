"""
Procedural flight schedule for a WAO training session.

* Take-offs per base follow the national time-of-day profile
  (scenario.sortie_plan: morning / afternoon waves, almost nothing at
  lunch and dinner) scaled to the base's daily sorties. Slots are
  spaced evenly in "expected formations" (+-40 % jitter), so the
  slot density follows the profile; each slot is one formation of
  1 / 2 / 4 aircraft and the expected aircraft count matches.
* The planner books a MOA for every formation: the nearest MOA of
  the WAO pool that is free in the planned slot (ETA .. ETA +
  mission time). When nothing is free, the MOA that frees first.
* Plan disruption: with the difficulty's probability a formation
  overruns its slot (short: 3 - 9 min -> the next sortie holds;
  long: 11 - 25 min -> the WAO reassigns after 10 min of waiting).
* Other units (shared MOAs): occupants at start and arrivals
  during the session that take a MOA as soon as it is free; both
  follow the same time-of-day profile.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from knowledge.geodesy import distance_nm
from operations.airspace import Airspace
from operations.data.korea_mcrc import (
    BACKGROUND_CALLSIGNS,
    BASE_AIRCRAFT,
    BASE_CALLSIGNS,
)
from operations.sortie import Sortie
from scenario.sortie_plan import (
    DAILY_SORTIES,
    DIFFICULTIES,
    FLYING_DAY_END_S,
    FLYING_DAY_START_S,
    FORMATION_MIX,
    MEAN_FORMATION,
    PROFILE_PEAK,
    base_rate,
    national_rate,
)

# mean national rate over the flying day (sorties / h)
MEAN_NATIONAL_RATE = DAILY_SORTIES / ((FLYING_DAY_END_S - FLYING_DAY_START_S) / 3600.0)
STEP_S = 30.0

TRANSIT_SPEED_KT = 420.0
DEPARTURE_ALLOWANCE_S = 300.0       # take-off to TCA exit / hand-off
MISSION_TIME_S = (2100.0, 3000.0)   # 35 - 50 min in the MOA
SLOT_BUFFER_S = 120.0
LAST_TAKEOFF_MARGIN_S = 600.0


@dataclass(slots=True)
class _Slot:
    start: float
    end: float
    callsign: str


@dataclass(slots=True)
class GeneratedSchedule:
    sorties: list[Sortie] = field(default_factory=list)

    @property
    def own(self) -> list[Sortie]:
        return [s for s in self.sorties if not s.initial_moa_occupant]

    @property
    def background(self) -> list[Sortie]:
        return [s for s in self.sorties if s.initial_moa_occupant]

    def aircraft_count(self) -> int:
        return sum(s.formation_size for s in self.own)


def _formation_size(rng: random.Random) -> int:
    r = rng.random()
    acc = 0.0
    for size, p in FORMATION_MIX.items():
        acc += p
        if r < acc:
            return size
    return 2


class _Callsigns:
    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.used: set[str] = set()

    def make(self, prefixes: list[str]) -> str:
        for _ in range(500):
            name = f"{self.rng.choice(prefixes)}{self.rng.randint(1, 9)}{self.rng.randint(1, 4)}"
            if name not in self.used:
                self.used.add(name)
                return name
        name = f"{prefixes[0]}{len(self.used)}"
        self.used.add(name)
        return name


def generate_schedule(
    airspace: Airspace,
    position: str,
    daily_sorties: dict[str, float],
    difficulty: str,
    start_clock_s: float,
    duration_s: float,
    rng: random.Random,
) -> GeneratedSchedule:
    params = DIFFICULTIES[difficulty]
    wao = airspace.wao_positions[position]
    moas = list(airspace.moas.values())
    callsigns = _Callsigns(rng)
    slots: dict[str, list[_Slot]] = {m.identifier: [] for m in moas}
    schedule = GeneratedSchedule()

    def free_at(moa_id: str, start: float, end: float) -> bool:
        return all(s.end + SLOT_BUFFER_S <= start or s.start >= end + SLOT_BUFFER_S for s in slots[moa_id])

    def first_free(moa_id: str, after: float, length: float) -> float:
        t = after
        for slot in sorted(slots[moa_id], key=lambda s: s.start):
            if slot.end + SLOT_BUFFER_S <= t or slot.start >= t + length + SLOT_BUFFER_S:
                continue
            t = max(t, slot.end + SLOT_BUFFER_S)
        return t

    # -- other units already working in the MOAs at T+0 ---------------
    # busier waves -> more MOAs taken (average of the last 45 min)
    recent = sum(national_rate(start_clock_s - k * 300.0) for k in range(1, 10)) / 9.0
    occupancy = min(0.9, params.background_factor * min(1.6, recent / MEAN_NATIONAL_RATE))
    for moa in moas:
        if rng.random() >= occupancy:
            continue
        release = rng.uniform(300.0, 2700.0)
        callsign = callsigns.make(BACKGROUND_CALLSIGNS)
        sortie = Sortie(
            callsign=callsign, base_id=wao.base_ids[0], aircraft_type=rng.choice(["KF16", "F15K", "FA50"]),
            formation_size=rng.choice([2, 2, 4]), planned_moa=moa.identifier,
            takeoff_time=-1800.0, mission_duration_s=release + 1800.0,
            initial_moa_occupant=True, occupant_release_time=release,
        )
        if rng.random() < params.overrun_probability:
            sortie.overrun_s = _overrun(rng)
            sortie.overrun_notice_s = rng.uniform(240.0, min(600.0, max(240.0, release - 60.0)))
        slots[moa.identifier].append(_Slot(-1800.0, release, callsign))
        schedule.sorties.append(sortie)

    # -- own sorties: take-off slots following the daily profile -----
    last_takeoff = max(60.0, duration_s - LAST_TAKEOFF_MARGIN_S)
    events: list[tuple[float, str]] = []
    for base_id in wao.base_ids:
        daily = max(0.0, daily_sorties.get(base_id, 0.0))
        if daily <= 0.0:
            continue
        # cumulative expected formations on a 30 s grid
        grid = [0.0]
        cumulative = [0.0]
        t = 0.0
        while t < last_takeoff:
            rate = base_rate(daily, start_clock_s + t) / MEAN_FORMATION  # formations / h
            t += STEP_S
            grid.append(t)
            cumulative.append(cumulative[-1] + rate * STEP_S / 3600.0)
        target = rng.uniform(0.0, 1.0)                   # random phase
        index = 1
        while target < cumulative[-1]:
            while cumulative[index] < target:
                index += 1
            c0, c1 = cumulative[index - 1], cumulative[index]
            frac = (target - c0) / (c1 - c0) if c1 > c0 else 0.0
            events.append((30.0 + grid[index - 1] + frac * STEP_S, base_id))
            target += rng.uniform(0.6, 1.4)              # jittered slots
    events.sort()

    for takeoff, base_id in events:
        base = airspace.bases[base_id]
        mission = rng.uniform(*MISSION_TIME_S)
        ranked = sorted(moas, key=lambda m: distance_nm(base.location, m.entry.location))

        def eta(moa) -> float:
            return takeoff + DEPARTURE_ALLOWANCE_S + distance_nm(base.location, moa.entry.location) / TRANSIT_SPEED_KT * 3600.0

        chosen = next((m for m in ranked if free_at(m.identifier, eta(m), eta(m) + mission)), None)
        if chosen is None:
            chosen = min(ranked, key=lambda m: first_free(m.identifier, eta(m), mission))
        start = max(eta(chosen), first_free(chosen.identifier, eta(chosen), mission))
        callsign = callsigns.make(BASE_CALLSIGNS.get(base_id, ["FIGHTER"]))
        sortie = Sortie(
            callsign=callsign,
            base_id=base_id,
            aircraft_type=rng.choice(BASE_AIRCRAFT.get(base_id, ["KF16"])),
            formation_size=_formation_size(rng),
            planned_moa=chosen.identifier,
            takeoff_time=round(takeoff, 1),
            mission_duration_s=round(mission, 1),
        )
        if rng.random() < params.overrun_probability:
            sortie.overrun_s = _overrun(rng)
            sortie.overrun_notice_s = rng.uniform(240.0, 600.0)
        slots[chosen.identifier].append(_Slot(start, start + mission, callsign))
        schedule.sorties.append(sortie)

    # -- other units arriving in shared MOAs during the session -------
    # thinning: candidate arrivals at the peak rate, kept with
    # probability profile(t) / peak
    peak_per_hour = params.background_factor * len(moas) * 0.25 * PROFILE_PEAK / MEAN_NATIONAL_RATE
    t = 300.0 + rng.expovariate(max(peak_per_hour, 1e-6) / 3600.0)
    while t < duration_s - 300.0 and peak_per_hour > 0:
        if rng.random() < national_rate(start_clock_s + t) / PROFILE_PEAK:
            moa = rng.choice(moas)
            mission = rng.uniform(*MISSION_TIME_S)
            sortie = Sortie(
                callsign=callsigns.make(BACKGROUND_CALLSIGNS),
                base_id=wao.base_ids[0], aircraft_type=rng.choice(["KF16", "F15K", "FA50"]),
                formation_size=rng.choice([2, 2, 4]), planned_moa=moa.identifier,
                takeoff_time=round(t, 1), mission_duration_s=round(mission, 1),
                initial_moa_occupant=True,
            )
            schedule.sorties.append(sortie)
        t += rng.expovariate(peak_per_hour / 3600.0)

    return schedule


def _overrun(rng: random.Random) -> float:
    if rng.random() < 0.5:
        return round(rng.uniform(180.0, 540.0), 1)
    return round(rng.uniform(660.0, 1500.0), 1)
