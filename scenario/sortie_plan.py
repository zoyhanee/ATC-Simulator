"""
Fighter sortie volume, time-of-day profile and difficulty presets
for the WAO training sessions.

Daily flying (as given by the user)
-----------------------------------
* ROKAF fighter sorties per day: normally 450 - 500; a surge day
  reaches about 720 (more is almost never seen)
* Flying from about 07:00 to 21:30 local, with almost no take-offs
  at lunch (12:00-13:00) and dinner (18:00-19:00). On a 720-sortie
  day the morning and afternoon waves peak close to 100 sorties per
  hour nationally.

National hourly profile on a 720-sortie day (sorties launched in
each hour; other days scale it, e.g. 475 / day peaks at 66 / h):

    07  08  09  10  11 | 12 | 13  14  15  16  17 | 18 | 19  20  21(-21:30)
    25  65  95 100  65 |  5 | 55  95 100  60  20 |  5 | 15  10   5

A base launches `daily_b * profile(h) / 720` sorties in hour h. The
national total is shared by 10 fighter wings by weight: Daegu, Seosan
and Jungwon (main fighter fleets) 1.4, the others 1.0
(operations.data.korea_mcrc.BASE_SORTIE_WEIGHT). Sacheon is not
counted: its KT-1 training stays in the 26 area; only its 52nd test
group sorties and KT-1 VFR returns are managed (generated separately).

                 main-fleet base   other base   (sum)
    TRAINING 240      30              21         237
    NORMAL   475      59              42         471
    HARD     600      75              54         603
    SURGE    720      90              64         718

A sortie is counted per aircraft (a 4-ship = 4 sorties); the
formation mix below averages 2.5 aircraft.
"""

from __future__ import annotations

from dataclasses import dataclass

# national sorties on the day HOURLY_PROFILE describes (= SURGE)
DAILY_SORTIES = 720.0
NORMAL_DAILY_RANGE = (450.0, 500.0)
FLYING_DAY_START_S = 7 * 3600.0
FLYING_DAY_END_S = 21.5 * 3600.0
FIGHTER_BASES = 10          # wings counted in the national daily sorties

# national sorties launched per hour, by local hour (rate per hour;
# the 21 h slot is only 30 min long: 10/h -> 5 sorties)
HOURLY_PROFILE: dict[int, float] = {
    7: 25, 8: 65, 9: 95, 10: 100, 11: 65,
    12: 5,
    13: 55, 14: 95, 15: 100, 16: 60, 17: 20,
    18: 5,
    19: 15, 20: 10, 21: 10,
}
PROFILE_PEAK = max(HOURLY_PROFILE.values())
BASE_DAILY_SORTIES = DAILY_SORTIES / FIGHTER_BASES

# formation size -> probability
FORMATION_MIX: dict[int, float] = {1: 0.10, 2: 0.60, 4: 0.30}
MEAN_FORMATION = sum(size * p for size, p in FORMATION_MIX.items())


def in_flying_window(clock_s: float) -> bool:
    clock_s %= 86400.0
    return FLYING_DAY_START_S <= clock_s < FLYING_DAY_END_S


def national_rate(clock_s: float) -> float:
    """
    National sorties per hour at a local time (0 outside the window).
    """

    if not in_flying_window(clock_s):
        return 0.0
    return float(HOURLY_PROFILE.get(int(clock_s % 86400.0 // 3600), 0.0))


def profile_total() -> float:
    total = 0.0
    t = FLYING_DAY_START_S
    while t < FLYING_DAY_END_S:
        total += national_rate(t) / 60.0
        t += 60.0
    return total


def base_rate(daily_sorties: float, clock_s: float) -> float:
    """
    Sorties per hour of a base flying `daily_sorties` a day.
    """

    return daily_sorties * national_rate(clock_s) / DAILY_SORTIES


def sorties_between(daily_sorties: float, start_clock_s: float, end_clock_s: float, step_s: float = 60.0) -> float:
    """
    Expected sorties a base launches between two local times.
    """

    total = 0.0
    t = start_clock_s
    while t < end_clock_s:
        dt = min(step_s, end_clock_s - t)
        total += base_rate(daily_sorties, t) * dt / 3600.0
        t += dt
    return total


@dataclass(frozen=True, slots=True)
class Difficulty:
    key: str
    name_ko: str
    name_en: str
    national_daily: float       # national fighter sorties per day
    overrun_probability: float  # a MOA occupant overruns its slot
    civil_per_hour: float       # generated civil flights (SIM traffic)


DIFFICULTIES: dict[str, Difficulty] = {
    d.key: d
    for d in (
        Difficulty("EASY", "교육", "TRAINING", 240.0, 0.10, 6.0),
        Difficulty("NORMAL", "보통", "NORMAL", 475.0, 0.20, 10.0),
        Difficulty("HARD", "어려움", "HARD", 600.0, 0.30, 16.0),
        Difficulty("SURGE", "최대", "SURGE", 720.0, 0.40, 22.0),
    )
}
DIFFICULTY_ORDER = ["EASY", "NORMAL", "HARD", "SURGE"]


def national_allocation(difficulty: str = "NORMAL") -> dict[str, float]:
    """
    Daily sorties of every fighter base: the national total of the
    difficulty split by BASE_SORTIE_WEIGHT, rounded half up per base
    (bases of the same weight get the same number; the sum may differ
    from the national total by a sortie or two).
    """

    from operations.data.korea_mcrc import BASE_SORTIE_WEIGHT

    national = DIFFICULTIES[difficulty].national_daily
    total_weight = sum(BASE_SORTIE_WEIGHT.values())
    return {
        base: float(int(national * weight / total_weight + 0.5))
        for base, weight in BASE_SORTIE_WEIGHT.items()
    }


def national_equivalent(daily: dict[str, float]) -> float:
    """
    National daily total implied by some bases' daily sorties.
    """

    from operations.data.korea_mcrc import BASE_SORTIE_WEIGHT

    weight = sum(BASE_SORTIE_WEIGHT.get(b, 1.0) for b in daily)
    if weight <= 0:
        return 0.0
    return sum(daily.values()) * sum(BASE_SORTIE_WEIGHT.values()) / weight


def default_daily(base_ids: list[str], difficulty: str = "NORMAL") -> dict[str, float]:
    """
    Daily sorties of each base at a difficulty (see national_allocation;
    a base outside the table gets an average share).
    """

    from operations.data.korea_mcrc import SACHEON

    allocation = national_allocation(difficulty)
    average = DIFFICULTIES[difficulty].national_daily / FIGHTER_BASES
    return {
        base: allocation.get(base, float(round(average)))
        for base in base_ids if base != SACHEON
    }


def fmt_clock(clock_s: float) -> str:
    clock_s %= 86400.0
    return f"{int(clock_s // 3600):02d}:{int(clock_s % 3600 // 60):02d}"


@dataclass(slots=True)
class WAOSessionConfig:
    """
    Settings chosen on the setup screen.
    """

    position: str = "WAO1"
    difficulty: str = "NORMAL"
    daily_sorties: dict[str, float] | None = None   # base -> sorties / day
    start_clock_s: float = 9 * 3600.0                # local time at T+0
    duration_s: float = 3600.0
    seed: int = 7
    # observation model of the trainee / AI (runtime.observation_model):
    # RADAR_NET (long-range radar sites), recorded with the session; the
    # IDEAL and single RADAR observations were retired (phase 0-6b4b)
    observation: str = "RADAR_NET"
    # RADAR_NET sites as recorded with a session (None: the default
    # list, operations.radar_sites) - a replay uses the recorded ones
    radar_sites: list | None = None
    # confirmed day flight plan (operations.day_plan.DayPlan);
    # None: generated from difficulty / seed / daily_sorties
    day_plan: object | None = None
    # inject a converging civil flight for every trainee sortie in
    # transit (sim.encounters) - separation training
    encounters: bool = False
    # EncounterInjector parameters (None: its defaults); recorded with
    # the session so a replay injects the same traffic
    encounter_params: dict | None = None

    def resolved_daily(self, base_ids: list[str]) -> dict[str, float]:
        daily = default_daily(base_ids, self.difficulty)
        if self.daily_sorties:
            daily.update({b: float(v) for b, v in self.daily_sorties.items() if b in daily})
        return daily

    def to_record(self, base_ids: list[str], plan=None) -> dict:
        record = {
            "position": self.position,
            "difficulty": self.difficulty,
            "start_clock": fmt_clock(self.start_clock_s),
            "start_clock_s": self.start_clock_s,
            "observation": self.observation,
            "duration_s": self.duration_s,
            "seed": self.seed,
            "encounters": self.encounters,
        }
        if plan is None:
            daily = self.resolved_daily(base_ids)
            end = self.start_clock_s + self.duration_s
            record["daily_sorties"] = daily
            record["expected_sorties"] = {
                b: round(sorties_between(v, self.start_clock_s, end), 2) for b, v in daily.items()
            }
            return record
        end = self.start_clock_s + self.duration_s
        record["daily_sorties"] = {b: float(plan.aircraft_count(b)) for b in base_ids}
        record["planned_in_session"] = {
            b: sum(e.formation_size for e in plan.for_base(b) if self.start_clock_s <= e.takeoff_s < end)
            for b in base_ids
        }
        record["day_plan"] = plan.to_dict()
        return record
