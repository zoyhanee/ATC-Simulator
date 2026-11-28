"""
Day flight plans for all fighter wings and their conversion into the
sorties of one training session.

generate_day_plan
-----------------
* Take-offs per base follow the national time-of-day profile
  (scenario.sortie_plan: morning / afternoon waves, almost nothing at
  lunch and dinner) scaled to the base's daily sorties. Slots are
  spaced evenly in "expected formations" (+-40 % jitter); each slot is
  one formation of 1 / 2 / 4 aircraft, so the expected aircraft count
  matches the daily sorties.
* Successive take-offs of a base are at least 2 min apart.
* The planner books a MOA of the base's WAO board for every formation,
  nationally (boards share MOAs): the nearest MOA free in the planned
  slot; when none is free, the take-off is moved later to the MOA
  that frees first.
* Sacheon is not in the national volume (KT-1 training stays in the
  26 area). Generated for it: 0 - 3 52nd test group sorties to the
  test area (09:00 - 16:30) and about 10 single-ship KT-1 VFR returns
  that touch and go at Jungwon / Yecheon / Gwangju in the afternoon.
* Callsigns: formations "PREFIX A", single ships "PREFIX11".

session_sorties
---------------
* sorties of the trainee WAO's bases taking off in the session window
  are real departures handed to the trainee,
* sorties of other wings (and own sorties launched before the session)
  that use a MOA of the trainee's board occupy it at their planned
  time - already in the MOA at the start, or arriving later as soon as
  the MOA is free,
* 52nd test sorties fly to the test area when the trainee is WAO6,
* KT-1 VFR returns are flown when the trainee is on their hand-off
  chain: deployment base WAO -> WAO6 -> Sacheon approach,
* plan disruption: with the difficulty's probability a sortie overruns
  its slot (short: 3 - 9 min -> the next sortie holds; long:
  11 - 25 min -> the WAO reassigns after 10 min of waiting).
"""

from __future__ import annotations

import random

from operations.airspace import Airspace
from operations.data.korea_mcrc import (
    BASE_AIRCRAFT,
    BASE_CALLSIGNS,
    KT1_CALLSIGNS,
    KT1_DEPLOY_BASES,
    KT1_RETURN_WINDOW,
    KT1_RETURNS_PER_DAY,
    SACHEON,
    TEST_GROUP_AIRCRAFT,
    TEST_GROUP_AREA,
    TEST_GROUP_CALLSIGNS,
    TEST_GROUP_SORTIES,
    approach_position,
)
from operations.day_plan import (
    ALL_BASES,
    FLYING_DAY_END_S,
    FLYING_DAY_START_S,
    MOA_BUFFER_S,
    WAO_OF_BASE,
    DayPlan,
    PlannedSortie,
    pool_of,
    transit_s,
)
from operations.sortie import Sortie
from scenario.sortie_plan import FORMATION_MIX, MEAN_FORMATION, base_rate, national_allocation

STEP_S = 30.0
MISSION_TIME_S = (2100.0, 3000.0)   # 35 - 50 min in the MOA
MAX_PLAN_DELAY_S = 1800.0


def _formation_size(rng: random.Random) -> int:
    r = rng.random()
    acc = 0.0
    for size, p in FORMATION_MIX.items():
        acc += p
        if r < acc:
            return size
    return 2


def takeoff_slots(daily: float, rng: random.Random) -> list[float]:
    """
    Take-off times (local seconds) of one base over the flying day.
    """

    if daily <= 0:
        return []
    grid = [FLYING_DAY_START_S]
    cumulative = [0.0]
    t = FLYING_DAY_START_S
    while t < FLYING_DAY_END_S:
        rate = base_rate(daily, t) / MEAN_FORMATION  # formations / h
        t += STEP_S
        grid.append(t)
        cumulative.append(cumulative[-1] + rate * STEP_S / 3600.0)
    times = []
    target = rng.uniform(0.0, 1.0)
    index = 1
    while target < cumulative[-1]:
        while cumulative[index] < target:
            index += 1
        c0, c1 = cumulative[index - 1], cumulative[index]
        frac = (target - c0) / (c1 - c0) if c1 > c0 else 0.0
        times.append(grid[index - 1] + frac * STEP_S)
        target += rng.uniform(0.6, 1.4)
    return times


def generate_day_plan(
    difficulty: str = "NORMAL",
    seed: int = 0,
    daily_overrides: dict[str, float] | None = None,
) -> DayPlan:
    rng = random.Random(f"day/{difficulty}/{seed}")
    daily = national_allocation(difficulty)
    for base, value in (daily_overrides or {}).items():
        if base in daily:
            daily[base] = float(value)
    plan = DayPlan(difficulty=difficulty, seed=seed, source="AUTO")
    plan.generation = {"difficulty": difficulty, "seed": seed, "daily": dict(daily)}

    events = sorted((t, base) for base in ALL_BASES if base in daily for t in takeoff_slots(daily[base], rng))
    booked: dict[str, list[tuple[float, float]]] = {}

    def first_free(moa_id: str, after: float, length: float) -> float:
        t = after
        for start, end in sorted(booked.get(moa_id, [])):
            if end + MOA_BUFFER_S <= t or start >= t + length + MOA_BUFFER_S:
                continue
            t = max(t, end + MOA_BUFFER_S)
        return t

    for takeoff, base in events:
        mission = round(rng.uniform(*MISSION_TIME_S) / 60.0) * 60.0
        slot = plan.free_takeoff_slot(base, takeoff)
        if slot is None:
            continue
        pool = sorted(pool_of(base), key=lambda m: transit_s(base, m))
        best = None
        for rank, moa_id in enumerate(pool):
            eta = slot + transit_s(base, moa_id)
            delay = first_free(moa_id, eta, mission) - eta
            key = (delay > 0, delay, rank)
            if best is None or key < best[0]:
                best = (key, moa_id, delay)
        _, moa_id, delay = best
        if delay > 0:
            if delay > MAX_PLAN_DELAY_S:
                continue
            slot = plan.free_takeoff_slot(base, slot + delay)
            if slot is None:
                continue
        size = _formation_size(rng)
        entry = plan.add(PlannedSortie(
            entry_id=0,
            callsign=plan.unique_callsign(rng.choice(BASE_CALLSIGNS.get(base, ["FIGHTER"])), formation=size > 1),
            base_id=base,
            aircraft_type=rng.choice(BASE_AIRCRAFT.get(base, ["KF16"])),
            formation_size=size,
            takeoff_s=round(slot),
            planned_moa=moa_id,
            mission_s=mission,
        ))
        booked.setdefault(moa_id, []).append((entry.entry_s, entry.end_s))
    _sacheon(plan, rng)
    plan.source = "AUTO"
    plan.confirmed = False
    return plan


def _sacheon(plan: DayPlan, rng: random.Random) -> None:
    """
    Sacheon sorties managed by the WAO: 52nd test group and KT-1 VFR
    returns from deployments.
    """

    for _ in range(rng.randint(*TEST_GROUP_SORTIES)):
        slot = plan.free_takeoff_slot(SACHEON, rng.uniform(9 * 3600.0, 16.5 * 3600.0))
        if slot is None:
            continue
        size = 2 if rng.random() < 0.2 else 1
        plan.add(PlannedSortie(
            entry_id=0, callsign=plan.unique_callsign(TEST_GROUP_CALLSIGNS[0], formation=size > 1),
            base_id=SACHEON, aircraft_type=rng.choice(TEST_GROUP_AIRCRAFT), formation_size=size,
            takeoff_s=round(slot), planned_moa=TEST_GROUP_AREA,
            mission_s=round(rng.uniform(1800.0, 3600.0) / 60.0) * 60.0, kind="TEST",
        ))
    count = max(0, KT1_RETURNS_PER_DAY + rng.randint(-2, 2))
    for _ in range(count):
        deploy = rng.choice(KT1_DEPLOY_BASES)
        slot = plan.free_takeoff_slot(deploy, rng.uniform(*KT1_RETURN_WINDOW))
        if slot is None:
            continue
        plan.add(PlannedSortie(
            entry_id=0, callsign=plan.unique_callsign(KT1_CALLSIGNS[0]), base_id=SACHEON,
            aircraft_type="KT1", formation_size=1, takeoff_s=round(slot), planned_moa="",
            mission_s=0.0, kind="KT1_RTB", deploy_base=deploy,
        ))


def kt1_chain(deploy_base: str) -> list[str]:
    """Hand-off chain of a KT-1 VFR return to Sacheon."""
    first = WAO_OF_BASE[deploy_base]
    chain = [first]
    if first != WAO_OF_BASE[SACHEON]:
        chain.append(WAO_OF_BASE[SACHEON])
    return chain + [approach_position(SACHEON)]


def session_sorties(
    plan: DayPlan,
    position: str,
    airspace: Airspace,
    start_clock_s: float,
    duration_s: float,
    overrun_probability: float,
    rng: random.Random,
) -> list[Sortie]:
    end_clock = start_clock_s + duration_s
    board = set(airspace.moas)
    sorties: list[Sortie] = []
    for entry in sorted(plan.entries, key=lambda e: (e.takeoff_s, e.entry_id)):
        own = WAO_OF_BASE.get(entry.base_id) == position
        in_window = start_clock_s <= entry.takeoff_s < end_clock
        if entry.kind == "KT1_RTB":
            chain = kt1_chain(entry.deploy_base)
            if position in chain and in_window:
                sorties.append(Sortie(
                    callsign=entry.callsign, base_id=entry.deploy_base, aircraft_type=entry.aircraft_type,
                    formation_size=1, planned_moa="", takeoff_time=entry.takeoff_s - start_clock_s,
                    mission_duration_s=0.0, kind="TRANSIT", destination_base=entry.base_id,
                    handoff_chain=chain,
                ))
            continue
        if entry.kind == "TEST" and not (own and in_window):
            continue
        if own and in_window:
            sortie = Sortie(
                callsign=entry.callsign, base_id=entry.base_id, aircraft_type=entry.aircraft_type,
                formation_size=entry.formation_size, planned_moa=entry.planned_moa,
                takeoff_time=entry.takeoff_s - start_clock_s, mission_duration_s=entry.mission_s,
                kind=entry.kind,
            )
        elif entry.planned_moa in board and entry.end_s > start_clock_s and entry.entry_s < end_clock:
            in_moa = entry.entry_s <= start_clock_s
            sortie = Sortie(
                callsign=entry.callsign, base_id=entry.base_id, aircraft_type=entry.aircraft_type,
                formation_size=entry.formation_size, planned_moa=entry.planned_moa,
                takeoff_time=entry.entry_s - start_clock_s, mission_duration_s=entry.mission_s,
                initial_moa_occupant=True,
                occupant_release_time=(entry.end_s - start_clock_s) if in_moa else None,
            )
        else:
            continue
        if rng.random() < overrun_probability:
            sortie.overrun_s = _overrun(rng)
            sortie.overrun_notice_s = rng.uniform(240.0, 600.0)
        sorties.append(sortie)
    return sorties


def _overrun(rng: random.Random) -> float:
    if rng.random() < 0.5:
        return round(rng.uniform(180.0, 540.0), 1)
    return round(rng.uniform(660.0, 1500.0), 1)
