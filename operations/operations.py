from __future__ import annotations

from dataclasses import dataclass, field
from uuid import NAMESPACE_URL, UUID, uuid5

from bus import InProcessBus, v1
from core.flight_data import FlightDataStore
from knowledge.aircraft import Aircraft
from knowledge.aircraft_performance import get_performance
from knowledge.flight_rules import FlightRules
from knowledge.geodesy import initial_bearing_deg
from knowledge.location import Location
from knowledge.waypoint import Waypoint
from operations.adiz import adiz_name_at, build_adiz_zones, civil_identity_at
from operations.adsb import AdsbFlights
from operations.airspace import MOA, Airspace
from operations.cdcm import CDCM_CODES, CDCM_DUE_S, assess_reported
from operations.coordination import CoordinationLink
from operations.flight_data import NAV_CODE, FlightDataPublisher, civil_plan_of, strip_fields, strip_for
from operations.flight_plans import FlightPlanInbox
from operations.handoff import HandoffManager
from operations.moa_board import MOABoard
from operations.position_names import (  # noqa: F401 (re-exported)
    ACC_POSITION,
    INSTRUCTOR,
    departure_position,
)
from operations.runway import (
    RunwayDirection,
    SurfaceWind,
    departure_handoff_point,
    find_direction,
    select_active,
)
from operations.sortie import Sortie, SortieStatus
from operations.ssr import SsrCodes
from runtime.sim_event import EventKind, SimEvent
from runtime.world import World
from sim.exercise_script import ExerciseScript
from sim.positions import SimulatedPositions
from sim.traffic import SimulatedTraffic


@dataclass(slots=True)
class DelayInjection:
    """
    At `report_time` the weapons controller reports that the
    current occupant of `moa_id` will release the MOA at
    `new_release_time` (simulation seconds).
    """

    report_time: float
    moa_id: str
    new_release_time: float


@dataclass(slots=True)
class CivilFlight:
    """
    Background civil (GAT) flight controlled by ACC.
    """

    callsign: str
    aircraft_type: str
    spawn_time: float
    route: list[Waypoint]
    altitude_ft: float
    speed_kt: float
    origin: str | None = None
    destination: str | None = None
    # set by the core when the flight is activated (CO_FLIGHT_ACTIVATED);
    # the simulator keeps its own record of the flights it started
    spawned: bool = False
    aircraft_id: UUID | None = None
    # copied to the aircraft's metadata (e.g. encounter_for)
    metadata: dict | None = None


@dataclass(frozen=True, slots=True)
class _ReportedFlight:
    """A starting flight as reported to the core (position, pilot's fuel report)."""

    location: Location | None
    fuel_min: float | None


@dataclass(slots=True)
class TrackInfo:
    """
    Per-track information shown on the radar data block and
    provided to agents through the Observation.
    """

    callsign: str
    category: str
    aircraft_type: str
    formation_size: int
    owner: str | None
    offered_to: str | None
    offered_at: float | None
    nav_mode: str
    holding_fix: str | None
    fuel_minutes: float | None
    planned_moa: str | None = None
    assigned_moa: str | None = None
    sortie_status: str | None = None
    base_id: str | None = None
    identity: str = "U"
    origin: str | None = None
    destination: str | None = None
    sortie_kind: str | None = None          # MOA / TEST / TRANSIT
    destination_base: str | None = None     # TRANSIT
    next_position: str | None = None        # who the owner hands it to
    mission_duration_s: float | None = None
    cdcm_responsible: str | None = None     # WAO that does the CDCM
    commit_target: str | None = None        # callsign of the commit target
    # Where the ground truth of this track comes from: SIM (simulated
    # dynamics) or ADSB (a real civil report, dead-reckoned between
    # snapshots). report_time = sim time the last ADS-B report was valid.
    track_source: str = "SIM"
    adsb_hex: str | None = None
    report_time: float | None = None


@dataclass(slots=True)
class RunwayState:
    """
    Surface wind and active runway of one base.
    manual=True when the instructor has overridden the selection.
    """

    base_id: str
    wind: SurfaceWind
    active: RunwayDirection | None
    manual: bool = False


@dataclass(slots=True)
class OperationsConfig:
    weapons_controller_accept_radius_nm: float = 15.0
    weapons_controller_altitude_margin_ft: float = 3000.0
    weapons_controller_accept_delay_s: float = 5.0
    departure_climb_limit_ft: float = 15000.0
    departure_speed_kt: float = 350.0
    approach_accept_radius_nm: float = 30.0
    # Scheduled sorties reserve their planned MOA this long before
    # take-off (inf: the whole schedule is booked at start)
    reservation_lead_s: float = float("inf")


class Operations:
    """
    MCRC operational context: airspace, flight schedule (sorties),
    MOA occupancy board, hand-off state and the simulated
    counterpart positions (base departure controllers, weapons
    controllers / 항공통제사, ACC).

    The trainee (or AI agent) plays one WAO position.
    """

    def __init__(
        self,
        airspace: Airspace,
        sorties: list[Sortie],
        trainee_position: str,
        civil_flights: list[CivilFlight] | None = None,
        delays: list[DelayInjection] | None = None,
        seed: int = 0,
        config: OperationsConfig | None = None,
        winds: dict[str, SurfaceWind] | None = None,
        live_traffic=None,
    ) -> None:
        self.airspace = airspace
        self.sorties: dict[str, Sortie] = {s.callsign: s for s in sorties}
        self.trainee_position = trainee_position
        self.civil_flights = list(civil_flights or [])
        # sim.encounters.EncounterInjector (separation training), optional
        self.encounters = None
        # scripted MOA delays: the simulator plays them from its own copy (sim.exercise_script)
        self.delays = list(delays or [])
        self.seed = seed
        self.config = config or OperationsConfig()
        self.board = MOABoard(list(airspace.moas))
        self.handoff = HandoffManager()
        # simulated counterpart positions (simulator side) and the
        # Coordination messages they act through (phase 0-2 slice C)
        self.coordination = CoordinationLink(self)
        # the simulator's own copy of the plan (T12, phase 0-6b3c)
        script = ExerciseScript(self.sorties.values(), self.civil_flights, self.delays)
        self.positions = SimulatedPositions(self, script)
        self.traffic = SimulatedTraffic(self, script)
        # flight strips / MOA board as messages (slice C3)
        self.flight_data = FlightDataPublisher(self)
        self.now = 0.0
        self.tick = 0
        self._sortie_by_aircraft: dict[UUID, Sortie] = {}
        self.identities: dict[UUID, str] = {}
        # tracks whose ID was set by a controller (no automatic re-ID)
        self.manual_identities: set[UUID] = set()
        # ADIZ zones for the automatic civil ID (KADIZ first)
        self.adiz_zones = build_adiz_zones(airspace.adiz)
        self.adiz_check_interval_s = 4.0
        self._callsigns: dict[UUID, str] = {}
        # sim.live_traffic.LiveTrafficManager (real ADS-B traffic, simulator side) and the
        # core's ADS-B flights it reports to (AdsbBatch, phase 0-3e)
        self.live_traffic = live_traffic
        self.adsb = AdsbFlights(self)
        # the live feed's route database also serves the core (origin / destination of its ADS-B flights)
        self.adsb.routes = getattr(live_traffic, "routes", None)
        self.flight_plans = FlightPlanInbox(self)
        # local time of day at T+0 (None: scenario without a clock)
        self.clock_offset_s: float | None = None
        # setup-screen settings of a generated session (for the log)
        self.session_config: dict | None = None
        self.runways: dict[str, RunwayState] = {}
        # Commit: divert-capable asset -> target track
        self.commits: dict[UUID, UUID] = {}
        # SSR codes of the flight plans (phase 0-3): the core correlates
        # its system tracks with the plans by the transponder code
        self.ssr = SsrCodes()
        # cleared values and fuel estimates of the flights (core flight data, phase 0-3b)
        self.flight_store = FlightDataStore()
        # the core's air picture of the current tick (set_picture)
        self.picture = None
        # flights the core has ended (terminated, mission completed): their tracks go at once
        self.ended_flights: set[UUID] = set()
        self.active_flights: set[UUID] = set()           # started (CO_FLIGHT_ACTIVATED), not ended yet
        for sortie in sorted(self.sorties.values(), key=lambda s: (s.takeoff_time, s.callsign)):
            self.ssr.assign(sortie.callsign, military=True)
        for flight in sorted(self.civil_flights, key=lambda f: (f.spawn_time, f.callsign)):
            self.ssr.assign(flight.callsign, military=False)
        default_wind = SurfaceWind(0.0, 0.0)
        for base_id in airspace.bases:
            wind = (winds or {}).get(base_id, default_wind)
            self.runways[base_id] = RunwayState(
                base_id=base_id,
                wind=wind,
                active=self._auto_runway(base_id, wind, None),
            )
        self._moa_by_controller: dict[str, MOA] = {
            moa.controller_position: moa for moa in airspace.moas.values()
        }

    # ------------------------------------------------------------------
    # Lookup helpers
    # ------------------------------------------------------------------

    def aircraft_id_for(self, callsign: str) -> UUID:
        return uuid5(NAMESPACE_URL, f"atc-sim/{self.seed}/{callsign}")

    def set_picture(self, observation) -> None:
        """The core's air picture of this tick (system tracks + flight data), for command validation."""
        self.picture = observation

    def flight_known(self, aircraft_id) -> bool:
        """
        The core holds this flight as flying (phase 0-6b1): a flight it
        started and has not ended, or live ADS-B traffic it still tracks.
        Replaces asking the simulator whether the aircraft exists.
        """
        return aircraft_id in self.active_flights or self.adsb.get(aircraft_id) is not None

    def flight_ids(self) -> list[UUID]:
        """
        The flights the core holds now (phase 0-6b2): those with a
        hand-off record, those flying and the live ADS-B flights.
        """
        ids = dict.fromkeys(self.handoff.owners())
        ids.update(dict.fromkeys(self.active_flights))
        ids.update((flight.flight_id, None) for flight in self.adsb)
        return list(ids)

    def flight_ended(self, aircraft_id) -> bool:
        """The core has ended this flight (terminated, or its mission in the MOA completed)."""
        return aircraft_id in self.ended_flights

    def flight_view(self, aircraft_id: UUID):
        """
        What the core knows of a flight it manages, for validating a
        command (commands.flight_view): performance of the planned type,
        present level from the system track, route from the flight data.
        The type is the sortie's, the civil plan's or, for live ADS-B
        traffic, the feed's. None for a flight it does not manage
        (an aircraft without a flight plan, the legacy scenarios).
        """

        from commands.flight_view import FlightView

        if self.handoff.owner(aircraft_id) is None:
            return None
        sortie = self._sortie_by_aircraft.get(aircraft_id)
        aircraft_type = sortie.aircraft_type if sortie is not None else None
        if aircraft_type is None:
            plan = next((f for f in self.civil_flights if f.aircraft_id == aircraft_id), None)
            aircraft_type = plan.aircraft_type if plan is not None else None
        if aircraft_type is None:
            adsb = self.adsb.get(aircraft_id)        # the feed's type ("" -> the default airliner, phase 0-3e)
            aircraft_type = adsb.aircraft_type if adsb is not None else None
        if aircraft_type is None:
            return None
        picture = getattr(self, "picture", None)
        seen = picture.aircraft_states.get(aircraft_id) if picture is not None else None
        record = self.flight_store.get(aircraft_id)
        return FlightView(
            performance=get_performance(aircraft_type),
            altitude_ft=seen.location.altitude if seen is not None else None,
            has_route=record is not None and bool(record.route),
        )

    def flight_rules_of(self, aircraft_id: UUID) -> FlightRules:
        """
        Flight rules of a flight for the STCA. The flight plans carry none
        yet: every flight is separated as IFR (as the simulated aircraft
        are; a KT-1 VFR return is marked VFR only in its metadata).
        """
        return FlightRules.IFR

    def ssr_code_for(self, callsign: str) -> int:
        """Flight-plan SSR code of a flight (allocated now for a plan added later, e.g. an encounter)."""
        return self.ssr.assign(callsign, military=callsign in self.sorties)

    def sortie_for(self, aircraft_id: UUID) -> Sortie | None:
        return self._sortie_by_aircraft.get(aircraft_id)

    def callsign_for(self, aircraft_id: UUID) -> str:
        return self._callsigns.get(aircraft_id, str(aircraft_id)[:8])

    def callsigns(self) -> dict[UUID, str]:
        """A copy of the callsigns the core has (the simulator's copy of the core's state, phase 0-6c2)."""
        return dict(self._callsigns)

    def knows_callsign(self, aircraft_id: UUID) -> bool:
        """The core has the flight's callsign (flight plan, live ADS-B identification)."""
        return aircraft_id in self._callsigns

    def register_callsign(self, aircraft_id: UUID, callsign: str) -> None:
        self._callsigns[aircraft_id] = callsign

    def identity_of(self, aircraft_id: UUID) -> str:
        return self.identities.get(aircraft_id, "U")

    def set_identity(
        self,
        world: World,
        aircraft_id: UUID,
        code: str,
        source: str | None = None,
        emit: bool = True,
        auto: bool = False,
        **extra,
    ) -> None:
        """
        auto=False (a controller decision) pins the ID: the automatic
        ADIZ-based re-identification no longer touches the track.
        """

        previous = self.identities.get(aircraft_id)
        self.identities[aircraft_id] = code
        if not auto:
            self.manual_identities.add(aircraft_id)
        if emit and previous != code:
            self.emit(
                world,
                EventKind.TRACK_IDENTITY_CHANGED,
                source=source,
                callsign=self.callsign_for(aircraft_id),
                previous=previous,
                identity=code,
                automatic=auto,
                **extra,
            )
        sortie = self.sortie_for(aircraft_id)
        if sortie is not None and code in CDCM_CODES and code != sortie.cdcm_code:
            self._record_cdcm(world, sortie, code, source)
        if code != "I" and aircraft_id in self.commits:
            self.cancel_commit(world, aircraft_id, source, reason="CDCM")

    def clear_manual_identity(
        self, world: World, aircraft_id: UUID, source: str | None = None
    ) -> None:
        """
        Return a track to automatic identification (civil: ADIZ based, at
        the system track's position in the core's air picture, phase 0-3e).
        """

        self.manual_identities.discard(aircraft_id)
        civil = next(((hex_id, callsign) for flight_id, hex_id, callsign in self._civil_tracks()
                      if flight_id == aircraft_id), None)
        state = self.picture.aircraft_states.get(aircraft_id) if self.picture is not None else None
        if civil is None or state is None:
            return                      # not a civil flight the core knows, or no track yet (the ADIZ check sets it)
        hex_id, callsign = civil
        self.set_identity(
            world, aircraft_id, civil_identity_at(self.adiz_zones, state.location, hex_id, callsign),
            source=source, auto=True, adiz=adiz_name_at(self.adiz_zones, state.location),
        )

    def _civil_tracks(self):
        """
        Civil flights the core knows, as (flight id, ICAO hex, callsign):
        the active civil flight plans, then the live ADS-B flights (operations.adsb).
        """

        for flight in self.civil_flights:
            if flight.spawned and flight.aircraft_id is not None and flight.aircraft_id not in self.ended_flights:
                yield flight.aircraft_id, None, flight.callsign
        for flight in self.adsb:
            yield flight.flight_id, flight.hex, flight.callsign

    def _auto_identify_civil(self, world: World) -> None:
        """
        Civil tracks take the identity of the ADIZ they are in
        (KADIZ -> F, JADIZ -> J, CADIZ -> C), re-evaluated as they
        move, unless a controller has set the ID. The position is the
        system track's in the core's air picture (phase 0-3d, T13: not the
        aircraft's); a flight without a track keeps its identity.
        """

        interval = max(1, int(round(self.adiz_check_interval_s)))
        if self.tick % interval:
            return
        picture = self.picture
        if picture is None:
            return
        states = picture.aircraft_states
        for aircraft_id, hex_id, callsign in list(self._civil_tracks()):
            if aircraft_id in self.manual_identities:
                continue
            state = states.get(aircraft_id)
            if state is None:
                continue
            code = civil_identity_at(self.adiz_zones, state.location, hex_id, callsign)
            if code != self.identities.get(aircraft_id):
                self.set_identity(
                    world, aircraft_id, code, source="ADIZ", auto=True,
                    adiz=adiz_name_at(self.adiz_zones, state.location),
                )

    def moa_for_controller(self, position: str) -> MOA | None:
        return self._moa_by_controller.get(position)

    def emit(
        self,
        world: World,
        kind: str,
        source: str | None = None,
        *,
        origin: str = "core",
        **data,
    ) -> None:
        world.emit(
            SimEvent(
                tick=self.tick,
                kind=kind,
                sim_time=self.now,
                source=source,
                data=data,
                origin=origin,
            )
        )

    # ------------------------------------------------------------------
    # Coordination with the simulated positions (phase 0-2 slice C)
    # ------------------------------------------------------------------

    def attach_bus(self, bus) -> None:
        """Coordination, ADS-B and flight-plan messages travel on the engine's bus (default: an own InProcessBus)."""
        self.coordination.attach(bus)
        self.adsb.attach(bus)
        self.flight_plans.attach(bus)
        self.traffic.script.attach(bus)             # the simulator flies the filed civil plans

    def close_readers(self) -> None:
        """The session ended on a bus that outlives it (phase 0-4d2): stop reading its messages."""
        self.coordination.detach()
        self.adsb.detach()
        self.flight_plans.detach()
        self.traffic.script.detach()

    def engine_bus(self):
        """The engine's bus (an own InProcessBus when no engine attached one)."""
        if self.coordination.bus is None:
            self.attach_bus(InProcessBus())
        return self.coordination.bus

    def flight_id_of(self, callsign: str) -> UUID:
        """The flight id of a callsign (a sortie, a plan's flight or a flight the core named, e.g. ADS-B)."""
        return self._aircraft_of(callsign)

    def _aircraft_of(self, callsign: str) -> UUID:
        sortie = self.sorties.get(callsign)
        if sortie is not None and sortie.aircraft_id is not None:
            return sortie.aircraft_id
        planned = self.aircraft_id_for(callsign)
        if self._callsigns.get(planned) == callsign:
            return planned
        # a callsign can come back on another flight (live ADS-B): the one still flying first
        named = [aircraft_id for aircraft_id, known in self._callsigns.items() if known == callsign]
        for aircraft_id in named:
            if self.flight_known(aircraft_id):
                return aircraft_id
        return named[0] if named else planned

    def apply_coordination(self, world: World, message) -> None:
        """
        Core side of a Coordination message from a simulated position
        (operations.coordination): flights started / ended, hand-off
        offers / acceptances, MOA delays, missions started / completed,
        identities (CDCM) reported by other WAOs, a base's runway or
        surface wind set by the instructor.
        """

        K = v1.CoordinationKind
        kind = message.kind
        if kind == K.CO_FLIGHT_ACTIVATED:
            self._flight_activated(world, message)
        elif kind == K.CO_HANDOFF_OFFER:
            self.offer_handoff(world, self._aircraft_of(message.callsign), message.from_position,
                               message.to_position)
        elif kind == K.CO_HANDOFF_ACCEPT:
            self._counterpart_accepts(world, message)
        elif kind == K.CO_MISSION_STARTED:
            self._mission_started(world, message)
        elif kind == K.CO_MISSION_COMPLETED:
            self._mission_completed(world, message)
        elif kind == K.CO_MOA_DELAY:
            self._moa_delay_reported(world, message)
        elif kind == K.CO_FLIGHT_TERMINATED:
            self._flight_terminated(world, message)
        elif kind == K.CO_IDENTITY_SET:
            self.set_identity(world, self._aircraft_of(message.callsign), message.text,
                              source=message.from_position)
        elif kind == K.CO_CLEARANCE:
            if message.cleared is not None:
                self.flight_store.apply_reported(self._aircraft_of(message.callsign), message.cleared)
        elif kind == K.CO_PILOT_REPORT:
            if message.value is not None:
                self.flight_store.report_fuel(self._aircraft_of(message.callsign), message.value)
        elif kind in (K.CO_ACTIVE_RUNWAY, K.CO_SURFACE_WIND):
            self._aerodrome_reported(world, message)
        else:
            raise ValueError(f"unhandled coordination {kind}")

    def _aerodrome_reported(self, world: World, message) -> None:
        """
        A base's active runway (text; empty: back to the wind) or surface
        wind (value = direction, value2 = speed) as set in the simulator
        (the instructor, phase 0-6b3d).
        """

        base_id = message.base_id
        if base_id not in self.runways:
            raise ValueError(f"base {base_id}")
        source = message.from_position or INSTRUCTOR
        if message.kind == v1.CoordinationKind.CO_ACTIVE_RUNWAY:
            self.set_active_runway(world, base_id, message.text or None, source=source)
        else:
            if message.value is None or message.value2 is None:
                raise ValueError(f"wind at {base_id}: no direction or speed")
            self.set_wind(world, base_id, SurfaceWind(message.value, message.value2), source=source)

    def _flight_activated(self, world: World, message) -> None:
        """
        A flight starts: a sortie is airborne under base departure
        control, a sortie of another unit is already working in its MOA
        (activated by the MOA's controller), or a civil flight enters
        under ACC.
        """

        callsign = message.callsign
        aircraft_id = self.aircraft_id_for(callsign)
        self.ended_flights.discard(aircraft_id)
        self.active_flights.add(aircraft_id)
        sortie = self.sorties.get(callsign)
        if sortie is None:
            self._civil_activated(world, message, aircraft_id)
            return
        sortie.aircraft_id = aircraft_id
        self._sortie_by_aircraft[aircraft_id] = sortie
        self._callsigns[aircraft_id] = callsign
        self.identities[aircraft_id] = "F"
        self.flight_store.open(aircraft_id)
        # the CDCM assessment uses the pilot's fuel report and the reported position (phase 0-3c)
        reported = self._reported_flight(aircraft_id, message)
        position = message.from_position
        moa = self.airspace.moas.get(message.moa_id)
        if moa is not None and position == moa.controller_position:
            self._occupant_activated(world, sortie, aircraft_id, reported, moa)
            return

        self._assess_cdcm(sortie, reported)
        self.handoff.assign(aircraft_id, position)
        sortie.status = SortieStatus.DEPARTURE
        if sortie.kind != "TRANSIT":
            self.board.reserve(sortie.assigned_moa, sortie.callsign)
        self.emit(
            world,
            EventKind.AIRCRAFT_SPAWNED,
            source=position,
            callsign=callsign,
            category="MILITARY",
            base=message.base_id,
            aircraft_type=sortie.aircraft_type,
            formation_size=sortie.formation_size,
            planned_moa=sortie.planned_moa,
            runway=message.text or None,
        )

    def _reported_flight(self, aircraft_id: UUID, message) -> _ReportedFlight:
        """
        What the core was told of a starting flight: position (value /
        value2 of CO_FLIGHT_ACTIVATED) and the pilot's fuel report. A
        flight started without a position has none (phase 0-3e).
        """

        reported = message.value is not None and message.value2 is not None
        record = self.flight_store.get(aircraft_id)
        return _ReportedFlight(
            location=Location(latitude=message.value, longitude=message.value2) if reported else None,
            fuel_min=record.fuel_min if record is not None else None,
        )

    def _occupant_activated(
        self, world: World, sortie: Sortie, aircraft_id: UUID, reported: _ReportedFlight, moa: MOA,
    ) -> None:
        self.handoff.assign(aircraft_id, moa.controller_position)
        release = sortie.occupant_release_time
        if release is None:
            release = max(self.now, sortie.takeoff_time) + sortie.mission_duration_s
            sortie.occupant_release_time = release
        # another unit's sortie already on its mission: CDCM done
        self._assess_cdcm(sortie, reported)
        self.identities[aircraft_id] = sortie.cdcm_expected or "F"
        sortie.cdcm_code, sortie.cdcm_time, sortie.cdcm_by = sortie.cdcm_expected, self.now, "SIM"
        self.board.occupy(moa.identifier, sortie.callsign, release)
        sortie.status = SortieStatus.WEAPONS_CONTROL
        if self.now > 0.0:
            self.emit(
                world,
                EventKind.MISSION_STARTED,
                source=moa.controller_position,
                callsign=sortie.callsign,
                moa=moa.identifier,
                expected_release_time=release,
                background=True,
            )

    def _civil_activated(self, world: World, message, aircraft_id: UUID) -> None:
        callsign = message.callsign
        flight = next(
            (f for f in self.civil_flights
             if f.callsign == callsign and f.aircraft_id in (None, aircraft_id)), None
        )
        if flight is None:
            raise ValueError(f"no flight plan for {callsign}")
        flight.spawned = True
        flight.aircraft_id = aircraft_id
        self._callsigns[aircraft_id] = callsign
        # the flight plan's cruise level and speed (ACC's clearance)
        self.flight_store.open(aircraft_id, altitude=flight.altitude_ft, speed_kt=flight.speed_kt,
                               route="PLAN" if len(flight.route) >= 2 else "")
        # ADIZ identification at the reported entry position (phase 0-3d); without one the
        # flight stays unknown until the ADIZ check finds its track (phase 0-3e)
        if message.value is not None and message.value2 is not None:
            entry = Location(latitude=message.value, longitude=message.value2)
            self.identities[aircraft_id] = civil_identity_at(self.adiz_zones, entry, None, callsign)
        else:
            self.identities[aircraft_id] = "U"
        self.handoff.assign(aircraft_id, message.from_position)
        extra = {"encounter_for": flight.metadata["encounter_for"]} \
            if flight.metadata and flight.metadata.get("encounter_for") else {}
        self.emit(
            world,
            EventKind.AIRCRAFT_SPAWNED,
            source=message.from_position,
            callsign=callsign,
            category="CIVIL",
            aircraft_type=flight.aircraft_type,
            **extra,
        )

    def _counterpart_accepts(self, world: World, message) -> None:
        aircraft_id = self._aircraft_of(message.callsign)
        position = message.from_position
        offered_at = self.handoff.offered_at(aircraft_id) or self.now
        previous = self.handoff.accept(aircraft_id, position)
        sortie = self.sortie_for(aircraft_id)
        if sortie is not None and sortie.kind == "TRANSIT":
            if previous == self.trainee_position:
                sortie.status = SortieStatus.HANDED_OFF
            elif sortie.status is SortieStatus.DEPARTURE:
                sortie.status = SortieStatus.WAO
        self.emit(
            world,
            EventKind.HANDOFF_ACCEPTED,
            source=position,
            callsign=message.callsign,
            from_position=previous,
            to_position=position,
            delay_s=round(self.now - offered_at, 1),
        )

    def _mission_started(self, world: World, message) -> None:
        sortie = self.sorties[message.callsign]
        release = message.value
        self.board.occupy(message.moa_id, sortie.callsign, release)
        sortie.status = SortieStatus.WEAPONS_CONTROL
        sortie.occupant_release_time = release
        self.emit(
            world,
            EventKind.MISSION_STARTED,
            source=message.from_position,
            callsign=sortie.callsign,
            moa=message.moa_id,
            planned_moa=sortie.planned_moa,
            expected_release_time=release,
        )

    def _mission_completed(self, world: World, message) -> None:
        moa_id = message.moa_id
        callsign = self.board.release(moa_id)
        sortie = self.sorties.get(callsign)
        if sortie is not None:
            sortie.status = SortieStatus.COMPLETE
            if sortie.aircraft_id is not None:
                self.ended_flights.add(sortie.aircraft_id)
                self.active_flights.discard(sortie.aircraft_id)
                self.handoff.remove(sortie.aircraft_id)
        self.emit(
            world,
            EventKind.MISSION_COMPLETED,
            source=message.from_position,
            callsign=callsign,
            moa=moa_id,
        )
        self.emit(
            world,
            EventKind.MOA_RELEASED,
            source=message.from_position,
            moa=moa_id,
            callsign=callsign,
        )

    def _moa_delay_reported(self, world: World, message) -> None:
        moa_id = message.moa_id
        self.board.delay(moa_id, message.value)
        occupant = self.sorties.get(message.callsign)
        if occupant is not None:
            occupant.occupant_release_time = message.value
            if not occupant.overrun_reported and message.value2 is not None:
                occupant.overrun_reported = True
                occupant.overrun_from = message.value2
        self.emit(
            world,
            EventKind.MOA_DELAY_REPORTED,
            source=message.from_position,
            moa=moa_id,
            occupant=message.callsign,
            previous_release_time=message.value2,
            new_release_time=message.value,
        )

    def issued_clearance(self, aircraft_id: UUID, command) -> None:
        """A flight clearance the core issued (ClearanceIssued): the flight data follows it."""
        self.flight_store.apply_clearance(aircraft_id, command)

    def _flight_terminated(self, world: World, message) -> None:
        self.ended_flights.add(self._aircraft_of(message.callsign))
        self.active_flights.discard(self._aircraft_of(message.callsign))
        self.flight_store.close(self._aircraft_of(message.callsign))
        self.handoff.remove(self._aircraft_of(message.callsign))
        sortie = self.sorties.get(message.callsign)
        if sortie is not None:
            sortie.status = SortieStatus.COMPLETE
        self.emit(
            world,
            EventKind.AIRCRAFT_REMOVED,
            source=message.from_position,
            callsign=message.callsign,
            reason=message.text,
        )

    # ------------------------------------------------------------------
    # Runways
    # ------------------------------------------------------------------

    def aerodrome_for(self, base_id: str):
        base = self.airspace.bases.get(base_id)
        chart = self.airspace.chart
        if base is None or chart is None or not base.icao:
            return None
        return chart.aerodromes.get(base.icao)

    def _auto_runway(self, base_id, wind, current):
        aerodrome = self.aerodrome_for(base_id)
        if aerodrome is None:
            return None
        return select_active(aerodrome, wind, current)

    def set_active_runway(
        self,
        world: World,
        base_id: str,
        label: str | None,
        source: str = INSTRUCTOR,
    ) -> None:
        """
        Set the active runway of a base. label None -> back to the
        wind-based automatic selection.
        """

        state = self.runways[base_id]
        previous = state.active.label if state.active else None
        if label is None:
            state.manual = False
            state.active = self._auto_runway(base_id, state.wind, previous)
        else:
            aerodrome = self.aerodrome_for(base_id)
            direction = find_direction(aerodrome, label) if aerodrome else None
            if direction is None:
                raise ValueError(f"Unknown runway {label} at {base_id}.")
            state.manual = True
            state.active = direction
        current = state.active.label if state.active else None
        self.emit(
            world,
            EventKind.ACTIVE_RUNWAY_CHANGED,
            source=source,
            base=base_id,
            previous=previous,
            active=current,
            manual=state.manual,
            wind=state.wind.label(),
        )
        # on the bus at once (0-4d): an instructor's change shows while paused, too
        self.flight_data.publish_aerodromes(self.coordination.bus)

    def set_wind(self, world: World, base_id: str, wind: SurfaceWind, source: str = INSTRUCTOR) -> None:
        state = self.runways[base_id]
        previous = state.wind
        state.wind = wind
        self.emit(
            world, EventKind.WIND_CHANGED, source=source, base=base_id,
            previous=previous.label(), wind=wind.label(),
            direction_deg=round(wind.direction_deg, 1), speed_kt=round(wind.speed_kt, 1),
        )
        if not state.manual:
            previous = state.active.label if state.active else None
            state.active = self._auto_runway(base_id, wind, previous)
            current = state.active.label if state.active else None
            if current != previous:
                self.emit(
                    world,
                    EventKind.ACTIVE_RUNWAY_CHANGED,
                    source="WIND",
                    base=base_id,
                    previous=previous,
                    active=current,
                    manual=False,
                    wind=wind.label(),
                )
        self.flight_data.publish_aerodromes(self.coordination.bus)

    def departure_geometry(self, base_id: str, moa: MOA):
        """
        (hand-off location, heading, climb limit ft, runway label)
        for a departure from `base_id` toward `moa`.
        """

        return self.departure_geometry_to(base_id, moa.entry.location)

    def departure_geometry_to(self, base_id: str, target: Location):
        state = self.runways.get(base_id)
        return self.departure_geometry_on(base_id, target, state.active if state is not None else None)

    def departure_geometry_on(self, base_id: str, target: Location, active):
        """Where a departure from `active` (the base's active runway; None: its departure fix) is handed over."""
        base = self.airspace.bases[base_id]
        chart = self.airspace.chart
        tca = chart.tca(base.tca_id) if chart is not None and base.tca_id else None
        if active is not None:
            import math as _math

            from knowledge.atmosphere import turn_rate_dps
            from operations.data.korea_mcrc import first_turn

            # pattern exit at departure speed, 60 deg of bank
            speed = self.config.departure_speed_kt
            radius = speed / 3600.0 / _math.radians(turn_rate_dps(speed, 60.0))
            location, heading = departure_handoff_point(
                active, target, tca, first_turn=first_turn(base_id), turn_radius_nm=radius,
            )
            limit = self.config.departure_climb_limit_ft
            if tca is not None:
                limit = max(6000.0, (tca.top_ft - 500.0) // 1000.0 * 1000.0)
            return location, heading, limit, active.label
        fix = base.departure_handoff
        location = fix.location if fix is not None else base.location
        heading = initial_bearing_deg(base.location, target)
        return location, heading, self.config.departure_climb_limit_ft, None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def initialize(self, world: World) -> None:
        """
        Place sorties that already occupy a MOA at scenario start.
        """

        self._reserve_upcoming()
        self.positions.core.sync()          # the scenario's start: the reservations made
        self.traffic.initial_occupants(world)

    def _reserve_upcoming(self) -> None:
        """
        Planned bookings: a scheduled sortie reserves its planned MOA
        (reservation_lead_s before take-off) so that other sorties
        are not sent there.
        """

        lead = self.config.reservation_lead_s
        for sortie in self.sorties.values():
            if sortie.initial_moa_occupant or sortie.status is not SortieStatus.SCHEDULED:
                continue
            if sortie.kind == "TRANSIT" or sortie.assigned_moa not in self.airspace.moas:
                continue
            if sortie.takeoff_time - self.now > lead:
                continue
            status = self.board.status(sortie.assigned_moa)
            if sortie.callsign not in status.reserved_by:
                self.board.reserve(sortie.assigned_moa, sortie.callsign)

    def _place_late_occupants(self, world: World) -> None:
        self.traffic.place_late_occupants(world)

    def _report_overruns(self, world: World) -> None:
        self.positions.report_overruns(world)

    def update(self, world: World, now: float, tick: int, dt: float) -> None:
        self.now = now
        self.tick = tick
        # the simulated positions read the core's state of the end of the last tick (phase 0-6c2)
        self.positions.core.sync()

        self._reserve_upcoming()
        self._place_late_occupants(world)
        self._spawn_sorties(world)
        self.positions.cdcm_of_other_waos(world)
        self._cdcm(world)
        self._transit_traffic(world)
        if self.encounters is not None:
            self.encounters.update(world, self)
        self.flight_plans.update()
        self._spawn_civil(world)
        if self.live_traffic is not None:
            self.live_traffic.update(world, self)
        self.adsb.update(world)
        self._auto_identify_civil(world)
        self._report_delays(world)
        self._report_overruns(world)
        self._weapons_controllers(world)
        self._complete_missions(world)
        self._complete_civil(world)

    # ------------------------------------------------------------------
    # Spawning
    # ------------------------------------------------------------------


    def _spawn_sorties(self, world: World) -> None:
        self.traffic.spawn_sorties(world)

    # ------------------------------------------------------------------
    # Transit flights (KT-1 VFR returns): hand-off chain
    # ------------------------------------------------------------------

    def next_position(self, aircraft_id: UUID) -> str | None:
        """
        Position the current owner hands the aircraft to next:
        transit -> next position of its chain, MOA / test sortie ->
        the area's weapons controller / area position.
        """

        sortie = self.sortie_for(aircraft_id)
        if sortie is None:
            return None
        if sortie.kind == "TRANSIT":
            owner = self.handoff.owner(aircraft_id)
            chain = sortie.handoff_chain
            if owner in chain:
                index = chain.index(owner)
                return chain[index + 1] if index + 1 < len(chain) else None
            return chain[0] if chain else None
        moa = self.airspace.moas.get(sortie.assigned_moa)
        return moa.controller_position if moa else None

    def transit_ready_for(self, aircraft: Aircraft, position: str, margin_nm: float = 0.0) -> bool:
        """Simulated positions' rule (sim.positions.SimulatedPositions.transit_ready_for)."""
        return self.positions.transit_ready_for(aircraft, position, margin_nm)

    def _transit_traffic(self, world: World) -> None:
        self.positions.transit_traffic(world)

    def _spawn_civil(self, world: World) -> None:
        self.traffic.spawn_civil(world)

    # ------------------------------------------------------------------
    # MOA board / weapons controllers
    # ------------------------------------------------------------------

    def _report_delays(self, world: World) -> None:
        self.positions.report_delays(world)

    def weapons_controller_can_accept(
        self,
        aircraft: Aircraft,
        moa: MOA,
    ) -> tuple[bool, str]:
        """Simulated positions' rule (sim.positions.SimulatedPositions.weapons_controller_can_accept)."""
        return self.positions.weapons_controller_can_accept(aircraft, moa)

    def _weapons_controllers(self, world: World) -> None:
        self.positions.weapons_controllers(world)

    def _complete_missions(self, world: World) -> None:
        self.positions.complete_missions(world)

    def _complete_civil(self, world: World) -> None:
        self.traffic.complete_civil(world)

    # ------------------------------------------------------------------
    # Agent-facing actions (used by commands)
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # CDCM / Commit (operations.cdcm)
    # ------------------------------------------------------------------

    def cdcm_responsible(self, sortie: Sortie) -> str | None:
        """The WAO of the departure base does the CDCM."""
        return self.airspace.position_for_base(sortie.base_id)

    def _assess_cdcm(self, sortie: Sortie, flight: _ReportedFlight) -> None:
        result = assess_reported(self, sortie, flight.fuel_min, flight.location, self.now)
        sortie.airborne_time = self.now
        sortie.cdcm_expected = result.code
        sortie.cdcm_margin_min = result.margin_min
        sortie.cdcm_reason = result.reason

    def _record_cdcm(self, world: World, sortie: Sortie, code: str, source: str | None) -> None:
        first = sortie.cdcm_code is None
        sortie.cdcm_code, sortie.cdcm_time, sortie.cdcm_by = code, self.now, source
        responsible = self.cdcm_responsible(sortie)
        self.emit(
            world,
            EventKind.CDCM,
            source=source,
            callsign=sortie.callsign,
            code=code,
            expected=sortie.cdcm_expected,
            correct=code == sortie.cdcm_expected,
            margin_min=sortie.cdcm_margin_min,
            delay_s=None if sortie.airborne_time is None else round(self.now - sortie.airborne_time, 1),
            responsible=responsible,
            first=first,
        )

    def _cdcm(self, world: World) -> None:
        """
        The trainee's overdue CDCM is reported once; commits on lost
        tracks end. (The simulated WAOs' CDCM of their own sorties is the
        simulator's step just before, sim.positions, phase 0-6c2.)
        """

        for sortie in self.sorties.values():
            if sortie.cdcm_code is not None or sortie.airborne_time is None or sortie.aircraft_id is None:
                continue
            if sortie.status is SortieStatus.COMPLETE or not self.flight_known(sortie.aircraft_id):
                continue
            responsible = self.cdcm_responsible(sortie)
            elapsed = self.now - sortie.airborne_time
            if responsible == self.trainee_position and elapsed >= CDCM_DUE_S and not sortie.cdcm_overdue_reported:
                sortie.cdcm_overdue_reported = True
                self.emit(world, EventKind.CDCM_OVERDUE, source=responsible, callsign=sortie.callsign,
                          expected=sortie.cdcm_expected, elapsed_s=round(elapsed, 1), responsible=responsible)
        for asset, target in list(self.commits.items()):
            if not self.flight_known(asset) or not self.flight_known(target):
                self.cancel_commit(world, asset, None, reason="TRACK_LOST")

    def commit(self, world: World, aircraft_id: UUID, target_id: UUID, source: str | None) -> None:
        previous = self.commits.get(aircraft_id)
        self.commits[aircraft_id] = target_id
        self.emit(
            world,
            EventKind.COMMIT_ASSIGNED,
            source=source,
            callsign=self.callsign_for(aircraft_id),
            target_callsign=self.callsign_for(target_id),
            target_identity=self.identity_of(target_id),
            previous_target=None if previous is None else self.callsign_for(previous),
        )

    def cancel_commit(self, world: World, aircraft_id: UUID, source: str | None, reason: str = "CONTROLLER") -> None:
        target = self.commits.pop(aircraft_id, None)
        if target is None:
            return
        self.emit(
            world,
            EventKind.COMMIT_CANCELLED,
            source=source,
            callsign=self.callsign_for(aircraft_id),
            target_callsign=self.callsign_for(target),
            reason=reason,
        )

    def accept_handoff(self, world: World, aircraft_id: UUID, position: str) -> None:
        offered_at = self.handoff.offered_at(aircraft_id) or self.now
        previous = self.handoff.accept(aircraft_id, position)
        sortie = self.sortie_for(aircraft_id)
        if sortie is not None and position in self.airspace.wao_positions:
            sortie.status = SortieStatus.WAO
        self.emit(
            world,
            EventKind.HANDOFF_ACCEPTED,
            source=position,
            callsign=self.callsign_for(aircraft_id),
            from_position=previous,
            to_position=position,
            delay_s=round(self.now - offered_at, 1),
        )

    def offer_handoff(
        self,
        world: World,
        aircraft_id: UUID,
        from_position: str,
        to_position: str,
    ) -> None:
        self.handoff.offer(aircraft_id, from_position, to_position, self.now)
        self.emit(
            world,
            EventKind.HANDOFF_OFFERED,
            source=from_position,
            callsign=self.callsign_for(aircraft_id),
            from_position=from_position,
            to_position=to_position,
        )

    def reassign_moa(
        self,
        world: World,
        aircraft_id: UUID,
        moa_id: str,
        position: str,
        reason: str,
        expected_wait_s: float | None,
    ) -> None:
        sortie = self.sortie_for(aircraft_id)
        if sortie is None:
            raise ValueError("Aircraft has no sortie.")
        previous = sortie.assigned_moa
        sortie.assigned_moa = moa_id
        sortie.history.append(f"{self.now:.0f}s {previous}->{moa_id}")
        self.board.reserve(moa_id, sortie.callsign)
        offered = self.handoff.offered_to(aircraft_id)
        if offered is not None and self.moa_for_controller(offered) is not None:
            self.handoff.cancel_offer(aircraft_id)
        self.emit(
            world,
            EventKind.MOA_REASSIGNED,
            source=position,
            callsign=sortie.callsign,
            from_moa=previous,
            to_moa=moa_id,
            reason=reason,
            expected_wait_s=expected_wait_s,
        )

    # ------------------------------------------------------------------
    # Observation
    # ------------------------------------------------------------------

    def knows_flight(self, flight_id: UUID) -> bool:
        """A flight the core manages or has a plan for: a sortie, an activated civil plan or an ADS-B flight."""
        return (self.handoff.owner(flight_id) is not None or self.sortie_for(flight_id) is not None
                or civil_plan_of(self, flight_id) is not None or self.adsb.get(flight_id) is not None)

    def track_info(self, flight) -> TrackInfo | None:
        """
        Data block / observation of a flight (its id, or an object with
        that id), from the core's own data only (phase 0-3e): every
        field comes from its FlightStrip (operations.flight_data) and
        flight data, and for live ADS-B traffic from the core's ADS-B
        flight. None for a flight the core does not know.
        (recording.track_info has the record's version with the
        simulated aircraft's values.)
        """

        flight_id = getattr(flight, "id", flight)
        if not self.knows_flight(flight_id):
            return None
        strip = strip_for(self, flight_id)
        record = self.flight_store.get(flight_id)
        adsb = self.adsb.get(flight_id)
        return TrackInfo(
            callsign=strip.callsign,
            category="MILITARY" if strip.category == v1.Category.CAT_MILITARY else "CIVIL",
            aircraft_type=strip.aircraft_type,
            formation_size=strip.formation_size,
            nav_mode=NAV_CODE[strip.nav_mode],
            holding_fix=strip.cleared.holding_fix or None,
            fuel_minutes=record.fuel_min if record is not None else None,
            origin=strip.origin or None,
            destination=strip.destination or None,
            track_source="ADSB" if adsb is not None else "SIM",
            adsb_hex=adsb.hex if adsb is not None else None,
            report_time=round(adsb.report_time, 3) if adsb is not None else None,
            **strip_fields(strip),
        )

    def publish_flight_data(self, world: World) -> None:
        """End of tick: changed flight strips, MOA states and runways on the engine bus."""
        self.flight_data.publish(world, self.coordination.bus)

    def all_sorties_done(self) -> bool:
        return all(
            sortie.status in (SortieStatus.WEAPONS_CONTROL, SortieStatus.COMPLETE, SortieStatus.HANDED_OFF)
            for sortie in self.sorties.values()
            if self.is_trainee_sortie(sortie)
        )

    def is_trainee_sortie(self, sortie: Sortie) -> bool:
        """
        Sorties the trainee WAO controls: departures of its bases to a
        MOA / test area, and transit flights with the trainee on their
        hand-off chain.
        """

        if sortie.initial_moa_occupant:
            return False
        if sortie.kind == "TRANSIT":
            return self.trainee_position in sortie.handoff_chain
        return self.airspace.position_for_base(sortie.base_id) == self.trainee_position
