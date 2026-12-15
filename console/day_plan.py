"""
The trainee WAO's day plan as the console's strip bay shows it (phase
0-4b3, docs/architecture/21_phase0_engine_split.md section 14.4): one
strip per sortie the position controls, and a MOA timeline (who is in
each MOA until when, who of the position is planned in next).

Built only from the bus messages kept in `console.picture` and the
static airspace (bases, MOAs, which WAO a base belongs to):

* the plan (callsign, type, formation, base, take-off, planned MOA,
  mission time, transit destination and hand-off chain) from the day
  plan (PlannedFlight); a sortie not yet airborne has only this;
* the state (phase, assigned MOA, owner, hand-off offer, holding, CDCM
  symbol) from the flight strip, once the core manages the flight;
* the MOA occupants and their expected release from the MOA board
  (MoaState), and an occupant's reported extension from the core's
  MOA_DELAY_REPORTED events;
* the ETA of an airborne sortie from its system track. A track whose
  speed is not estimated yet (`velocity_known` false) shows no ETA, like
  an airborne sortie without a track; it still holds its place in its
  MOA's queue (at the minimum speed), so the sorties behind it keep
  their wait.

`operations.flight_plan.build_flight_plan` is the same view read from
the core and the simulated aircraft (offline analysis); the tests check
this one against it. Times are simulation seconds.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from bus import v1
from knowledge.geodesy import distance_nm
from knowledge.location import Location

# planning assumptions for sorties not yet airborne (as operations.flight_plan)
DEPARTURE_ALLOWANCE_S = 300.0   # take-off to TCA exit / hand-off
PLANNING_SPEED_KT = 500.0       # fighter cruise (about M0.87)
TRANSIT_PLANNING_SPEED_KT = 200.0
REASSIGN_WAIT_S = 600.0         # WAO practice: > 10 min wait -> reassign

# strip phases (display order)
PHASE_ORDER = {"OFFER": 0, "WAO": 1, "HOLD": 1, ">WC": 2, ">NEXT": 2, "PREV": 3, "DEP": 3, "SCHED": 4,
               "WC": 5, "HO": 6, "DONE": 7}
KIND = {v1.FlightKind.KIND_MOA: "MOA", v1.FlightKind.KIND_TEST: "TEST", v1.FlightKind.KIND_TRANSIT: "TRANSIT"}
CDCM_MARK = {"I": "I", "A": "A", "F": "?"}


@dataclass(slots=True)
class BayStrip:
    callsign: str
    formation_size: int
    aircraft_type: str
    base_id: str
    base_icao: str | None
    takeoff_time: float
    planned_moa: str
    assigned_moa: str
    phase: str                     # SCHED DEP PREV OFFER WAO HOLD >WC >NEXT WC HO DONE
    eta: float | None              # arrival at the MOA entry / destination (estimate)
    entry_time: float | None       # MOA entry: eta + expected wait
    end_time: float | None         # expected end of the mission in the MOA
    free_time: float | None        # when the assigned MOA is free for it
    expected_wait_s: float         # free_time - eta (>= 0)
    extended: bool = False         # its MOA release was reported later (MOA_DELAY_REPORTED)
    airborne: bool = False         # the core manages the flight (it has a strip)
    kind: str = "MOA"              # MOA / TEST / TRANSIT
    destination_icao: str | None = None
    owner: str | None = None
    cdcm: str | None = None        # strip identity: I divert-capable, A RTB, F not yet done

    @property
    def reassigned(self) -> bool:
        return self.kind != "TRANSIT" and self.assigned_moa != self.planned_moa

    @property
    def mark(self) -> str:
        return CDCM_MARK.get(self.cdcm or "", " ")

    @property
    def advice(self) -> str | None:
        """Planning flag from the board (not an instruction): HOLD when a wait is expected, REASSIGN? beyond 10 min."""
        if self.kind == "TRANSIT" or self.phase not in ("SCHED", "DEP", "OFFER", "WAO", "HOLD"):
            return None
        if self.expected_wait_s > REASSIGN_WAIT_S:
            return "REASSIGN?"
        if self.expected_wait_s > 30.0:
            return "HOLD"
        return None


@dataclass(slots=True)
class TimelineBar:
    moa_id: str
    callsign: str
    start: float | None            # None: started before the window
    end: float | None              # None: open ended
    kind: str                      # OCCUPIED / OWN_PLANNED / OWN_AIRBORNE
    own: bool
    overrun_from: float | None = None   # reported extension starts here
    conflict: bool = False         # planned entry before the MOA is free
    airborne: bool = False


@dataclass(slots=True)
class DayPlanView:
    now: float
    strips: list[BayStrip] = field(default_factory=list)
    timeline: dict[str, list[TimelineBar]] = field(default_factory=dict)


def is_trainee_plan(plan: v1.PlannedFlight, position: str | None, airspace) -> bool:
    """Sorties the trainee WAO controls: departures of its bases to a MOA / test area, transits with it on the chain."""
    if position is None or plan.category != v1.Category.CAT_MILITARY or plan.background:
        return False
    if plan.kind == v1.FlightKind.KIND_TRANSIT:
        return position in plan.handoff_chain
    return airspace.position_for_base(plan.base_id) == position


def phase_of(plan: v1.PlannedFlight, strip: v1.FlightStrip | None, position: str | None, ended: set) -> str:
    if strip is None:
        return "DONE" if plan.callsign in ended else "SCHED"
    status = strip.status
    if status == v1.FlightStatus.FS_SCHEDULED:
        return "SCHED"
    if status == v1.FlightStatus.FS_COMPLETE:
        return "DONE"
    if status == v1.FlightStatus.FS_WEAPONS_CONTROL:
        return "WC"
    if status == v1.FlightStatus.FS_HANDED_OFF:
        return "HO"
    owner = strip.owner or None
    if strip.offered_to == position and owner != position:
        return "OFFER"
    if status == v1.FlightStatus.FS_DEPARTURE:
        return "DEP"
    if owner != position:
        return "PREV"          # another WAO has it (transit)
    if strip.offered_to:
        return ">NEXT" if plan.kind == v1.FlightKind.KIND_TRANSIT else ">WC"
    if strip.nav_mode == v1.NavMode.NAV_HOLD:
        return "HOLD"
    return "WAO"


def _location(track) -> Location:
    return Location(track.latitude, track.longitude, track.altitude_ft)


def estimate_eta(plan: v1.PlannedFlight, assigned_moa: str, airborne: bool, track, airspace,
                 now: float, speed_known: bool = True) -> float | None:
    """
    MOA / area entry, or (transit) arrival at the destination base; None
    when it cannot be estimated. `speed_known=False` also estimates a track
    whose speed is not estimated yet, at the minimum speed (for the queue
    of the sorties behind it, not to show).
    """

    moving = track is not None and (track.velocity_known or not speed_known)
    if plan.kind == v1.FlightKind.KIND_TRANSIT:
        destination = airspace.bases.get(plan.destination_base or "")
        if destination is None:
            return None
        if not airborne:
            start = airspace.bases.get(plan.base_id)
            if start is None:
                return None
            distance = distance_nm(start.location, destination.location)
            return max(now, plan.takeoff_time_s) + distance / TRANSIT_PLANNING_SPEED_KT * 3600.0
        if not moving:
            return None
        return now + distance_nm(_location(track), destination.location) / max(track.ground_speed_kt, 90.0) * 3600.0
    moa = airspace.moas.get(assigned_moa)
    if moa is None:
        return None
    if not airborne:
        base = airspace.bases.get(plan.base_id)
        if base is None:
            return None
        distance = distance_nm(base.location, moa.entry.location)
        return max(now, plan.takeoff_time_s) + DEPARTURE_ALLOWANCE_S + distance / PLANNING_SPEED_KT * 3600.0
    if not moving:
        return None
    return now + distance_nm(_location(track), moa.entry.location) / max(track.ground_speed_kt, 150.0) * 3600.0


def _release(picture, moa_id: str) -> tuple[str | None, float | None]:
    state = picture.moas.get(moa_id)
    if state is None:
        return None, None
    return state.occupant, state.expected_release_s


def build_day_plan(picture, airspace, include_done: bool = False) -> DayPlanView:
    now = picture.time_s
    position = picture.trainee_position
    view = DayPlanView(now=now)

    # planned entries per MOA in ETA order, so that a sortie behind another
    # planned sortie sees the later free time
    entries = []
    for plan in picture.plans.values():
        if not is_trainee_plan(plan, position, airspace):
            continue
        strip = picture.strip_of(plan.callsign)
        phase = phase_of(plan, strip, position, picture.ended)
        if phase == "DONE" and not include_done:
            continue
        airborne = strip is not None and phase != "SCHED"
        assigned = (strip.assigned_moa if strip is not None else "") or plan.planned_moa
        eta = queue_eta = None
        if phase not in ("WC", "DONE", "HO"):
            track = picture.track_of(plan.callsign)
            eta = queue_eta = estimate_eta(plan, assigned, airborne, track, airspace, now)
            if eta is None and airborne:
                # speed not estimated yet: no ETA to show, but it still holds its place in
                # the MOA queue, so the sorties behind it keep their wait
                queue_eta = estimate_eta(plan, assigned, airborne, track, airspace, now, speed_known=False)
        guessed = eta is None and queue_eta is not None        # only queued, not shown
        entries.append((queue_eta if queue_eta is not None else float("inf"), plan, strip, phase, assigned,
                        not guessed))
    entries.sort(key=lambda e: e[0])

    moa_free: dict[str, float] = {}
    for moa_id in airspace.moas:
        occupant, release = _release(picture, moa_id)
        moa_free[moa_id] = now if occupant is None else (release if release is not None else float("inf"))

    for eta_key, plan, strip, phase, assigned, shown in entries:
        kind = KIND.get(plan.kind, "MOA")
        base = airspace.bases.get(plan.base_id)
        eta = None if eta_key == float("inf") else eta_key
        end = entry = free = None
        wait = 0.0
        if kind == "TRANSIT":
            pass
        elif phase == "WC":
            occupant, release = _release(picture, assigned)
            end = release if occupant == plan.callsign else None
        elif eta is not None:
            free = moa_free.get(assigned, now)
            wait = max(0.0, free - eta)
            entry = eta + wait
            end = entry + plan.mission_duration_s
            moa_free[assigned] = end
        if not shown:
            eta = end = entry = free = None
            wait = 0.0
        destination = airspace.bases.get(plan.destination_base or "") if kind == "TRANSIT" else None
        view.strips.append(BayStrip(
            callsign=plan.callsign,
            formation_size=plan.formation_size,
            aircraft_type=plan.aircraft_type,
            base_id=plan.base_id,
            base_icao=base.icao if base is not None else None,
            takeoff_time=plan.takeoff_time_s,
            planned_moa=plan.planned_moa,
            assigned_moa=assigned,
            phase=phase,
            eta=eta,
            entry_time=entry,
            end_time=end,
            free_time=free,
            expected_wait_s=wait,
            extended=plan.callsign in picture.moa_delays,
            airborne=strip is not None,
            kind=kind,
            destination_icao=destination.icao if destination is not None else None,
            owner=(strip.owner or None) if strip is not None else None,
            cdcm=strip.identity if strip is not None else None,
        ))

    view.strips.sort(key=lambda s: (PHASE_ORDER.get(s.phase, 9), s.eta if s.eta is not None else s.takeoff_time))
    view.timeline = _timeline(picture, airspace, view)
    return view


def _timeline(picture, airspace, view: DayPlanView) -> dict[str, list[TimelineBar]]:
    position = picture.trainee_position
    timeline: dict[str, list[TimelineBar]] = {moa_id: [] for moa_id in airspace.moas}
    for moa_id, bars in timeline.items():
        occupant, release = _release(picture, moa_id)
        if occupant is None:
            continue
        plan = picture.plan_of(occupant)
        own = (plan is not None and not plan.background
               and airspace.position_for_base(plan.base_id) == position)
        extended_from = picture.moa_delays.get(occupant)
        overrun_from = extended_from if release is not None and extended_from is not None else None
        bars.append(TimelineBar(
            moa_id=moa_id, callsign=occupant, start=None, end=release, kind="OCCUPIED", own=own,
            overrun_from=overrun_from, airborne=occupant in picture.strips,
        ))
    for strip in view.strips:
        if strip.kind == "TRANSIT" or strip.phase in ("WC", "DONE", "HO") or strip.entry_time is None:
            continue
        timeline.setdefault(strip.assigned_moa, []).append(TimelineBar(
            moa_id=strip.assigned_moa, callsign=strip.callsign, start=strip.entry_time, end=strip.end_time,
            kind="OWN_PLANNED" if strip.phase == "SCHED" else "OWN_AIRBORNE",
            own=True, conflict=strip.expected_wait_s > 30.0, airborne=strip.airborne,
        ))
    return timeline
