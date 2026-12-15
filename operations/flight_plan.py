"""
Flight-plan view of a WAO position: one strip per sortie of the
position's bases, and a MOA timeline (who is in each MOA until when,
who is planned in next).

Derived from the operational state only (no hidden information): the
schedule, the MOA board, the hand-off state and the aircraft
positions. For offline analysis and datasets; the console's strip bay
draws the same view from the bus (console.day_plan, phase 0-4b3), checked
against this one in console/test/test_day_plan.py.

ETAs of airborne sorties use the observed track (`observed`: the
observation's aircraft states - radar position / ground speed) when
given, as the console and the agents do; an airborne sortie without a
radar track has no ETA. Without `observed` the true state is used
(offline analysis).

Times are simulation seconds.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from knowledge.aircraft import Aircraft
from knowledge.geodesy import distance_nm
from knowledge.nav_mode import NavMode
from operations.sortie import Sortie, SortieStatus

# planning assumptions for sorties not yet airborne / not yet with the WAO
DEPARTURE_ALLOWANCE_S = 300.0   # take-off to TCA exit / hand-off
PLANNING_SPEED_KT = 500.0       # fighter cruise (about M0.87)
REASSIGN_WAIT_S = 600.0         # WAO practice: > 10 min wait -> reassign

# strip phases (display order)
PHASE_ORDER = {"OFFER": 0, "WAO": 1, "HOLD": 1, ">WC": 2, ">NEXT": 2, "PREV": 3, "DEP": 3, "SCHED": 4,
               "WC": 5, "HO": 6, "DONE": 7}


@dataclass(slots=True)
class FlightStrip:
    callsign: str
    formation_size: int
    aircraft_type: str
    base_id: str
    base_icao: str | None
    takeoff_time: float
    planned_moa: str
    assigned_moa: str
    phase: str                     # SCHED DEP PREV OFFER WAO HOLD >WC >NEXT WC HO DONE
    eta: float | None              # arrival at the MOA entry (estimate)
    entry_time: float | None       # MOA entry: eta + expected wait
    end_time: float | None         # expected end of the mission in the MOA
    free_time: float | None        # when the assigned MOA is free for it
    expected_wait_s: float         # free_time - eta (>= 0)
    overrun_reported: bool = False
    aircraft_id: object | None = None
    kind: str = "MOA"                     # MOA / TEST / TRANSIT
    destination_icao: str | None = None   # TRANSIT
    owner: str | None = None
    # mission symbol (CDCM): F not yet done, I divert-capable, A RTB
    cdcm: str | None = None

    @property
    def reassigned(self) -> bool:
        return self.kind != "TRANSIT" and self.assigned_moa != self.planned_moa

    @property
    def advice(self) -> str | None:
        """
        Planning flag from the board (not an instruction):
        HOLD when a wait is expected, REASSIGN? beyond 10 min.
        """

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
    aircraft_id: object | None = None


@dataclass(slots=True)
class FlightPlanView:
    now: float
    strips: list[FlightStrip] = field(default_factory=list)
    timeline: dict[str, list[TimelineBar]] = field(default_factory=dict)


def _phase(operations, sortie: Sortie, aircraft: Aircraft | None) -> str:
    status = sortie.status
    if status is SortieStatus.SCHEDULED:
        return "SCHED"
    if status is SortieStatus.COMPLETE:
        return "DONE"
    if status is SortieStatus.WEAPONS_CONTROL:
        return "WC"
    if status is SortieStatus.HANDED_OFF:
        return "HO"
    if aircraft is None:
        return "DONE"
    offered_to = operations.handoff.offered_to(aircraft.id)
    owner = operations.handoff.owner(aircraft.id)
    if offered_to == operations.trainee_position and owner != operations.trainee_position:
        return "OFFER"
    if status is SortieStatus.DEPARTURE:
        return "DEP"
    if owner != operations.trainee_position:
        return "PREV"          # another WAO has it (transit)
    # owned by the trainee WAO
    if offered_to is not None:
        return ">NEXT" if sortie.kind == "TRANSIT" else ">WC"
    if aircraft.nav_mode is NavMode.HOLD:
        return "HOLD"
    return "WAO"


def estimate_eta(operations, sortie: Sortie, aircraft: Aircraft | None, now: float,
                 state=None) -> float | None:
    """
    MOA / area entry, or (transit) arrival at the destination base.
    `state`: the aircraft state to use (observed track); default the
    aircraft's true state.
    """

    if aircraft is not None and state is None:
        state = aircraft.state

    if sortie.kind == "TRANSIT":
        destination = operations.airspace.bases.get(sortie.destination_base or "")
        if destination is None:
            return None
        if aircraft is None:
            start = operations.airspace.bases[sortie.base_id].location
            return max(now, sortie.takeoff_time) + distance_nm(start, destination.location) / 200.0 * 3600.0
        speed = max(state.ground_speed, 90.0)
        return now + distance_nm(state.location, destination.location) / speed * 3600.0
    moa = operations.airspace.moas.get(sortie.assigned_moa)
    if moa is None:
        return None
    base = operations.airspace.bases.get(sortie.base_id)
    if sortie.status is SortieStatus.SCHEDULED or aircraft is None:
        if base is None:
            return None
        distance = distance_nm(base.location, moa.entry.location)
        return max(now, sortie.takeoff_time) + DEPARTURE_ALLOWANCE_S + distance / PLANNING_SPEED_KT * 3600.0
    distance = distance_nm(state.location, moa.entry.location)
    speed = max(state.ground_speed, 150.0)
    return now + distance / speed * 3600.0


def _occupant_end(operations, moa_id: str) -> tuple[str | None, float | None]:
    status = operations.board.status(moa_id)
    return status.occupant, status.expected_release_time


def build_flight_plan(operations, world, now: float, include_done: bool = False,
                      observed: dict | None = None) -> FlightPlanView:
    view = FlightPlanView(now=now)
    position = operations.trainee_position
    airspace = operations.airspace
    own = [s for s in operations.sorties.values() if operations.is_trainee_sortie(s)]

    # Planned entries per MOA (in ETA order) so that a sortie behind
    # another planned sortie sees the later free time.
    entries: list[tuple[float, Sortie, Aircraft | None, str]] = []
    for sortie in own:
        aircraft = world.get_entity(sortie.aircraft_id) if sortie.aircraft_id else None
        if not isinstance(aircraft, Aircraft):
            aircraft = None
        phase = _phase(operations, sortie, aircraft)
        if phase == "DONE" and not include_done:
            continue
        eta = None
        if phase not in ("WC", "DONE", "HO"):
            if aircraft is not None and observed is not None:
                state = observed.get(aircraft.id)
                eta = None if state is None else estimate_eta(operations, sortie, aircraft, now, state)
            else:
                eta = estimate_eta(operations, sortie, aircraft, now)
        entries.append((eta if eta is not None else float("inf"), sortie, aircraft, phase))
    entries.sort(key=lambda e: e[0])

    moa_free: dict[str, float] = {}
    for moa_id in airspace.moas:
        occupant, release = _occupant_end(operations, moa_id)
        moa_free[moa_id] = now if occupant is None else (release if release is not None else float("inf"))

    for eta_key, sortie, aircraft, phase in entries:
        base = airspace.bases.get(sortie.base_id)
        eta = None if eta_key == float("inf") else eta_key
        end = None
        entry = None
        free = None
        wait = 0.0
        if sortie.kind == "TRANSIT":
            end = None
        elif phase == "WC":
            occupant, release = _occupant_end(operations, sortie.assigned_moa)
            end = release if occupant == sortie.callsign else sortie.occupant_release_time
        elif eta is not None:
            free = moa_free.get(sortie.assigned_moa, now)
            wait = max(0.0, free - eta)
            entry = eta + wait
            end = entry + sortie.mission_duration_s
            moa_free[sortie.assigned_moa] = end
        view.strips.append(
            FlightStrip(
                callsign=sortie.callsign,
                formation_size=sortie.formation_size,
                aircraft_type=sortie.aircraft_type,
                base_id=sortie.base_id,
                base_icao=base.icao if base else None,
                takeoff_time=sortie.takeoff_time,
                planned_moa=sortie.planned_moa,
                assigned_moa=sortie.assigned_moa,
                phase=phase,
                eta=eta,
                entry_time=entry,
                end_time=end,
                free_time=free,
                expected_wait_s=wait,
                overrun_reported=sortie.overrun_reported,
                aircraft_id=sortie.aircraft_id if aircraft is not None else None,
                kind=sortie.kind,
                destination_icao=(
                    airspace.bases[sortie.destination_base].icao
                    if sortie.kind == "TRANSIT" and sortie.destination_base in airspace.bases else None
                ),
                owner=operations.handoff.owner(aircraft.id) if aircraft is not None else None,
                cdcm=operations.identity_of(aircraft.id) if aircraft is not None else None,
            )
        )

    view.strips.sort(key=lambda s: (PHASE_ORDER.get(s.phase, 9), s.eta if s.eta is not None else s.takeoff_time))
    view.timeline = _timeline(operations, view, now)
    return view


def _timeline(operations, view: FlightPlanView, now: float) -> dict[str, list[TimelineBar]]:
    timeline: dict[str, list[TimelineBar]] = {moa_id: [] for moa_id in operations.airspace.moas}
    position = operations.trainee_position
    for moa_id in timeline:
        occupant, release = _occupant_end(operations, moa_id)
        if occupant is None:
            continue
        sortie = operations.sorties.get(occupant)
        own = (
            sortie is not None and not sortie.initial_moa_occupant
            and operations.airspace.position_for_base(sortie.base_id) == position
        )
        overrun_from = None
        if sortie is not None and sortie.overrun_reported and release is not None:
            overrun_from = release - sortie.overrun_s
        timeline[moa_id].append(
            TimelineBar(
                moa_id=moa_id, callsign=occupant, start=None, end=release,
                kind="OCCUPIED", own=own, overrun_from=overrun_from,
                aircraft_id=sortie.aircraft_id if sortie else None,
            )
        )
    for strip in view.strips:
        if strip.kind == "TRANSIT" or strip.phase in ("WC", "DONE", "HO") or strip.entry_time is None:
            continue
        start = strip.entry_time
        timeline.setdefault(strip.assigned_moa, []).append(
            TimelineBar(
                moa_id=strip.assigned_moa, callsign=strip.callsign,
                start=start, end=strip.end_time,
                kind="OWN_PLANNED" if strip.phase == "SCHED" else "OWN_AIRBORNE",
                own=True, conflict=strip.expected_wait_s > 30.0,
                aircraft_id=strip.aircraft_id,
            )
        )
    return timeline
