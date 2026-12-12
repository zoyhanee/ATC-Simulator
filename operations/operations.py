from __future__ import annotations

from dataclasses import dataclass, field
from uuid import NAMESPACE_URL, UUID, uuid5

from knowledge.aircraft import Aircraft
from knowledge.aircraft_category import AircraftCategory
from knowledge.aircraft_state import AircraftState
from knowledge.geodesy import distance_nm, initial_bearing_deg
from operations.adiz import build_adiz_zones, civil_identity_at, adiz_name_at
from operations.cdcm import CDCM_CODES, CDCM_DUE_S, SIM_CDCM_DELAY_S, assess_sortie
from knowledge.location import Location
from knowledge.nav_mode import NavMode
from knowledge.route import Route
from knowledge.route_leg import RouteLeg
from knowledge.route_navigation import RouteNavigation
from knowledge.waypoint import Waypoint
from navigation.holding import HoldingPattern
from operations.airspace import MOA, Airspace
from operations.handoff import HandoffManager
from operations.moa_board import MOABoard
from operations.runway import (
    RunwayDirection,
    SurfaceWind,
    departure_handoff_point,
    find_direction,
    select_active,
)
from operations.sortie import Sortie, SortieStatus
from runtime.sim_event import EventKind, SimEvent
from runtime.world import World

ACC_POSITION = "ACC"


def departure_position(base_id: str) -> str:
    return f"DEP-{base_id}"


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
    reported: bool = False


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
    spawned: bool = False
    aircraft_id: UUID | None = None
    # copied to the aircraft's metadata (e.g. encounter_for)
    metadata: dict | None = None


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
        # operations.encounters.EncounterInjector (separation training), optional
        self.encounters = None
        self.delays = list(delays or [])
        self.seed = seed
        self.config = config or OperationsConfig()
        self.board = MOABoard(list(airspace.moas))
        self.handoff = HandoffManager()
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
        # operations.live_traffic.LiveTrafficManager (real ADS-B traffic)
        self.live_traffic = live_traffic
        # local time of day at T+0 (None: scenario without a clock)
        self.clock_offset_s: float | None = None
        # setup-screen settings of a generated session (for the log)
        self.session_config: dict | None = None
        self.runways: dict[str, RunwayState] = {}
        # Commit: divert-capable asset -> target track
        self.commits: dict[UUID, UUID] = {}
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

    def sortie_for(self, aircraft_id: UUID) -> Sortie | None:
        return self._sortie_by_aircraft.get(aircraft_id)

    def callsign_for(self, aircraft_id: UUID) -> str:
        return self._callsigns.get(aircraft_id, str(aircraft_id)[:8])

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
        Return a track to automatic identification (civil: ADIZ based).
        """

        self.manual_identities.discard(aircraft_id)
        aircraft = world.get_entity(aircraft_id)
        if isinstance(aircraft, Aircraft) and aircraft.category == AircraftCategory.CIVIL:
            self.set_identity(
                world, aircraft_id, self.civil_identity_for(aircraft),
                source=source, auto=True, adiz=self.adiz_of(aircraft),
            )

    def civil_identity_for(self, aircraft: Aircraft) -> str:
        return civil_identity_at(
            self.adiz_zones,
            aircraft.state.location,
            aircraft.metadata.get("adsb_hex"),
            aircraft.callsign,
        )

    def adiz_of(self, aircraft: Aircraft) -> str | None:
        return adiz_name_at(self.adiz_zones, aircraft.state.location)

    def _auto_identify_civil(self, world: World) -> None:
        """
        Civil tracks take the identity of the ADIZ they are in
        (KADIZ -> F, JADIZ -> J, CADIZ -> C), re-evaluated as they
        move, unless a controller has set the ID.
        """

        interval = max(1, int(round(self.adiz_check_interval_s)))
        if self.tick % interval:
            return
        for entity in list(world.aircraft()):
            if not isinstance(entity, Aircraft) or entity.category != AircraftCategory.CIVIL:
                continue
            if entity.id in self.manual_identities:
                continue
            code = self.civil_identity_for(entity)
            if code != self.identities.get(entity.id):
                self.set_identity(
                    world, entity.id, code, source="ADIZ", auto=True,
                    adiz=self.adiz_of(entity),
                )

    def moa_for_controller(self, position: str) -> MOA | None:
        return self._moa_by_controller.get(position)

    def emit(
        self,
        world: World,
        kind: str,
        source: str | None = None,
        **data,
    ) -> None:
        world.emit(
            SimEvent(
                tick=self.tick,
                kind=kind,
                sim_time=self.now,
                source=source,
                data=data,
            )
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
        source: str = "INSTRUCTOR",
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

    def set_wind(self, world: World, base_id: str, wind: SurfaceWind, source: str = "INSTRUCTOR") -> None:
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

    def departure_geometry(self, base_id: str, moa: MOA):
        """
        (hand-off location, heading, climb limit ft, runway label)
        for a departure from `base_id` toward `moa`.
        """

        return self.departure_geometry_to(base_id, moa.entry.location)

    def departure_geometry_to(self, base_id: str, target: Location):
        base = self.airspace.bases[base_id]
        state = self.runways.get(base_id)
        chart = self.airspace.chart
        tca = chart.tca(base.tca_id) if chart is not None and base.tca_id else None
        if state is not None and state.active is not None:
            from operations.data.korea_mcrc import first_turn
            from knowledge.atmosphere import turn_rate_dps
            import math as _math

            # pattern exit at departure speed, 60 deg of bank
            speed = self.config.departure_speed_kt
            radius = speed / 3600.0 / _math.radians(turn_rate_dps(speed, 60.0))
            location, heading = departure_handoff_point(
                state.active, target, tca, first_turn=first_turn(base_id), turn_radius_nm=radius,
            )
            limit = self.config.departure_climb_limit_ft
            if tca is not None:
                limit = max(6000.0, (tca.top_ft - 500.0) // 1000.0 * 1000.0)
            return location, heading, limit, state.active.label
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
        occupants = sorted(
            (s for s in self.sorties.values() if s.initial_moa_occupant and s.takeoff_time <= 0.0),
            key=lambda s: s.takeoff_time,
        )
        for sortie in occupants:
            # one occupant per MOA; a later one waits until it is free
            if self.board.status(sortie.assigned_moa).occupant is None:
                self._place_occupant(world, sortie)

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

    def _place_occupant(self, world: World, sortie: Sortie) -> None:
        """
        A sortie of another unit working in a (shared) MOA, owned by
        the weapons controller.
        """

        moa = self.airspace.moas[sortie.assigned_moa]
        aircraft = self._create_military(
            sortie,
            location=Location(
                latitude=moa.center.latitude,
                longitude=moa.center.longitude,
                altitude=moa.mid_altitude_ft,
            ),
            heading=0.0,
            speed=None,
        )
        aircraft.holding = HoldingPattern(
            fix_id=f"{moa.identifier}-C",
            fix=moa.center,
            inbound_course=0.0,
            leg_seconds=120.0,
        )
        aircraft.nav_mode = NavMode.HOLD
        world.add_entity(aircraft)
        self.handoff.assign(aircraft.id, moa.controller_position)
        release = sortie.occupant_release_time
        if release is None:
            release = max(self.now, sortie.takeoff_time) + sortie.mission_duration_s
            sortie.occupant_release_time = release
        # another unit's sortie already on its mission: CDCM done
        self._assess_cdcm(sortie, aircraft)
        self.identities[aircraft.id] = sortie.cdcm_expected or "F"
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

    def _place_late_occupants(self, world: World) -> None:
        for sortie in self.sorties.values():
            if not sortie.initial_moa_occupant or sortie.status is not SortieStatus.SCHEDULED:
                continue
            if self.now < sortie.takeoff_time:
                continue
            if self.board.status(sortie.assigned_moa).occupant is None:
                self._place_occupant(world, sortie)

    def _report_overruns(self, world: World) -> None:
        for sortie in self.sorties.values():
            if sortie.overrun_s <= 0.0 or sortie.overrun_reported:
                continue
            if sortie.status is not SortieStatus.WEAPONS_CONTROL:
                continue
            release = sortie.occupant_release_time
            if release is None or self.now < release - sortie.overrun_notice_s:
                continue
            status = self.board.status(sortie.assigned_moa)
            if status.occupant != sortie.callsign:
                continue
            sortie.overrun_reported = True
            new_release = release + sortie.overrun_s
            self.board.delay(sortie.assigned_moa, new_release)
            sortie.occupant_release_time = new_release
            moa = self.airspace.moas[sortie.assigned_moa]
            self.emit(
                world,
                EventKind.MOA_DELAY_REPORTED,
                source=moa.controller_position,
                moa=moa.identifier,
                occupant=sortie.callsign,
                previous_release_time=release,
                new_release_time=new_release,
            )

    def update(self, world: World, now: float, tick: int, dt: float) -> None:
        self.now = now
        self.tick = tick

        self._reserve_upcoming()
        self._place_late_occupants(world)
        self._spawn_sorties(world)
        self._cdcm(world)
        self._transit_traffic(world)
        if self.encounters is not None:
            self.encounters.update(world, self)
        self._spawn_civil(world)
        if self.live_traffic is not None:
            self.live_traffic.update(world, self)
        self._auto_identify_civil(world)
        self._report_delays(world)
        self._report_overruns(world)
        self._weapons_controllers(world)
        self._complete_missions(world)
        self._complete_civil(world)

    # ------------------------------------------------------------------
    # Spawning
    # ------------------------------------------------------------------

    def _create_military(
        self,
        sortie: Sortie,
        location: Location,
        heading: float,
        speed: float | None,
    ) -> Aircraft:
        aircraft = Aircraft(
            id=self.aircraft_id_for(sortie.callsign),
            callsign=sortie.callsign,
            aircraft_type=sortie.aircraft_type,
            category=AircraftCategory.MILITARY,
            formation_size=sortie.formation_size,
            state=AircraftState(location=location, heading=heading),
        )
        perf = aircraft.performance
        aircraft.state.ground_speed = speed if speed is not None else perf.cruise_speed_kt
        aircraft.state.target_speed = aircraft.state.ground_speed
        # military: normal cruise speed (cruise Mach) until assigned
        aircraft.state.cruise_speed = True
        aircraft.state.fuel_minutes = perf.endurance_min
        sortie.aircraft_id = aircraft.id
        self._sortie_by_aircraft[aircraft.id] = sortie
        self._callsigns[aircraft.id] = sortie.callsign
        self.identities[aircraft.id] = "F"
        return aircraft

    def _spawn_sorties(self, world: World) -> None:
        for sortie in self.sorties.values():
            if sortie.status is not SortieStatus.SCHEDULED:
                continue
            if self.now < sortie.takeoff_time:
                continue

            base = self.airspace.bases[sortie.base_id]
            transit = sortie.kind == "TRANSIT"
            if transit:
                destination = self.airspace.bases[sortie.destination_base]
                target = destination.location
            else:
                target = self.airspace.moas[sortie.assigned_moa].entry.location
            location, heading, climb_limit, runway = self.departure_geometry_to(base.identifier, target)
            speed = self.config.departure_speed_kt
            if transit:
                from operations.data.korea_mcrc import vfr_altitude
                from knowledge.aircraft_performance import get_performance

                climb_limit = min(climb_limit, vfr_altitude(initial_bearing_deg(location, target)))
                speed = get_performance(sortie.aircraft_type).cruise_speed_kt
            aircraft = self._create_military(
                sortie,
                location=Location(
                    latitude=location.latitude,
                    longitude=location.longitude,
                    altitude=max(3000.0, climb_limit - 2000.0),
                ),
                heading=heading,
                speed=speed,
            )
            if transit:
                aircraft.metadata["destination"] = destination.icao
                aircraft.metadata["flight_rules"] = "VFR"
            # Assume ~10 minutes of fuel used before hand-off.
            aircraft.state.fuel_minutes = max(
                0.0, aircraft.performance.endurance_min - 10.0
            )
            aircraft.nav_mode = NavMode.HEADING
            aircraft.state.target_heading = heading
            aircraft.state.target_altitude = climb_limit
            world.add_entity(aircraft)
            self._assess_cdcm(sortie, aircraft)

            dep = departure_position(base.identifier)
            self.handoff.assign(aircraft.id, dep)
            sortie.status = SortieStatus.DEPARTURE
            if not transit:
                self.board.reserve(sortie.assigned_moa, sortie.callsign)

            self.emit(
                world,
                EventKind.AIRCRAFT_SPAWNED,
                source=dep,
                callsign=sortie.callsign,
                category="MILITARY",
                base=base.identifier,
                aircraft_type=sortie.aircraft_type,
                formation_size=sortie.formation_size,
                planned_moa=sortie.planned_moa,
                runway=runway,
            )

            to_position = sortie.handoff_chain[0] if transit and sortie.handoff_chain else base.wao_position
            self.handoff.offer(aircraft.id, dep, to_position, self.now)
            self.emit(
                world,
                EventKind.HANDOFF_OFFERED,
                source=dep,
                callsign=sortie.callsign,
                from_position=dep,
                to_position=to_position,
            )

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
        """
        Can `position` take the transit aircraft: an approach within
        30 NM of the destination, a WAO when the aircraft is in (or
        within `margin_nm` of) its sector (sector = nearest fighter
        base, see korea_mcrc.sector_of).
        """

        from operations.data.korea_mcrc import sector_margin_nm

        sortie = self.sortie_for(aircraft.id)
        if position.startswith("APP-"):
            base = self.airspace.bases.get(position[4:])
            if base is None:
                return False
            return distance_nm(aircraft.state.location, base.location) <= self.config.approach_accept_radius_nm
        if position in self.airspace.wao_positions:
            return sector_margin_nm(self.airspace, aircraft.state.location, position) <= margin_nm
        return sortie is not None

    def _transit_traffic(self, world: World) -> None:
        from knowledge.aircraft_performance import get_performance
        from operations.data.korea_mcrc import vfr_altitude

        for sortie in self.sorties.values():
            if sortie.kind != "TRANSIT" or sortie.aircraft_id is None:
                continue
            if sortie.status in (SortieStatus.SCHEDULED, SortieStatus.COMPLETE):
                continue
            aircraft = world.get_entity(sortie.aircraft_id)
            if not isinstance(aircraft, Aircraft):
                continue
            destination = self.airspace.bases[sortie.destination_base]
            owner = self.handoff.owner(aircraft.id)
            offered = self.handoff.offered_to(aircraft.id)

            # simulated positions (other WAOs, approach) take their offers
            if offered is not None and offered != self.trainee_position:
                offered_at = self.handoff.offered_at(aircraft.id) or self.now
                if (
                    self.now - offered_at >= self.config.weapons_controller_accept_delay_s
                    and self.transit_ready_for(aircraft, offered, margin_nm=15.0)
                ):
                    previous = self.handoff.accept(aircraft.id, offered)
                    if previous == self.trainee_position:
                        sortie.status = SortieStatus.HANDED_OFF
                    elif sortie.status is SortieStatus.DEPARTURE:
                        sortie.status = SortieStatus.WAO
                    self.emit(
                        world, EventKind.HANDOFF_ACCEPTED, source=offered,
                        callsign=sortie.callsign, from_position=previous, to_position=offered,
                        delay_s=round(self.now - offered_at, 1),
                    )
                    owner, offered = offered, None

            if owner is None or owner == self.trainee_position or owner.startswith("DEP-"):
                continue
            # simulated controller: direct to the destination, VFR level
            bearing = initial_bearing_deg(aircraft.state.location, destination.location)
            distance = distance_nm(aircraft.state.location, destination.location)
            aircraft.nav_mode = NavMode.HEADING
            aircraft.navigation = None
            aircraft.holding = None
            aircraft.state.target_heading = bearing
            aircraft.state.turn_direction = None
            aircraft.state.target_mach = None
            aircraft.state.cruise_speed = True
            if owner.startswith("APP-"):
                aircraft.state.target_altitude = 3000.0
                if distance <= 5.0:
                    world.remove_entity(aircraft.id)
                    self.handoff.remove(aircraft.id)
                    sortie.status = SortieStatus.COMPLETE
                    self.emit(world, EventKind.AIRCRAFT_REMOVED, source=owner,
                              callsign=sortie.callsign, reason=f"landed {destination.icao}")
                continue
            if aircraft.state.target_altitude is None or aircraft.state.target_altitude > 10000.0:
                aircraft.state.target_altitude = vfr_altitude(bearing)
            next_position = self.next_position(aircraft.id)
            if offered is None and next_position is not None and self.transit_ready_for(aircraft, next_position):
                self.offer_handoff(world, aircraft.id, owner, next_position)

    def _spawn_civil(self, world: World) -> None:
        for flight in self.civil_flights:
            if flight.spawned or self.now < flight.spawn_time:
                continue
            if len(flight.route) < 2:
                continue

            start = flight.route[0].location
            legs = []
            previous = None
            for waypoint in flight.route[1:]:
                legs.append(RouteLeg(start=previous, end=waypoint))
                previous = waypoint

            aircraft = Aircraft(
                id=self.aircraft_id_for(flight.callsign),
                callsign=flight.callsign,
                aircraft_type=flight.aircraft_type,
                category=AircraftCategory.CIVIL,
                state=AircraftState(
                    location=Location(
                        latitude=start.latitude,
                        longitude=start.longitude,
                        altitude=flight.altitude_ft,
                    ),
                    heading=initial_bearing_deg(start, flight.route[1].location),
                    ground_speed=flight.speed_kt,
                    target_speed=flight.speed_kt,
                    target_altitude=flight.altitude_ft,
                ),
                navigation=RouteNavigation(route=Route(legs=legs)),
            )
            if flight.destination:
                aircraft.metadata["destination"] = flight.destination
            if flight.origin:
                aircraft.metadata["origin"] = flight.origin
            if flight.metadata:
                aircraft.metadata.update(flight.metadata)
            world.add_entity(aircraft)
            flight.spawned = True
            flight.aircraft_id = aircraft.id
            self._callsigns[aircraft.id] = flight.callsign
            self.identities[aircraft.id] = self.civil_identity_for(aircraft)
            self.handoff.assign(aircraft.id, ACC_POSITION)
            extra = {"encounter_for": flight.metadata["encounter_for"]} \
                if flight.metadata and flight.metadata.get("encounter_for") else {}
            self.emit(
                world,
                EventKind.AIRCRAFT_SPAWNED,
                source=ACC_POSITION,
                callsign=flight.callsign,
                category="CIVIL",
                aircraft_type=flight.aircraft_type,
                **extra,
            )

    # ------------------------------------------------------------------
    # MOA board / weapons controllers
    # ------------------------------------------------------------------

    def _report_delays(self, world: World) -> None:
        for delay in self.delays:
            if delay.reported or self.now < delay.report_time:
                continue
            delay.reported = True
            status = self.board.status(delay.moa_id)
            if status.occupant is None:
                continue
            previous = status.expected_release_time
            self.board.delay(delay.moa_id, delay.new_release_time)
            occupant = self.sorties.get(status.occupant)
            if occupant is not None:
                occupant.occupant_release_time = delay.new_release_time
            moa = self.airspace.moas[delay.moa_id]
            self.emit(
                world,
                EventKind.MOA_DELAY_REPORTED,
                source=moa.controller_position,
                moa=delay.moa_id,
                occupant=status.occupant,
                previous_release_time=previous,
                new_release_time=delay.new_release_time,
            )

    def weapons_controller_can_accept(
        self,
        aircraft: Aircraft,
        moa: MOA,
    ) -> tuple[bool, str]:
        sortie = self.sortie_for(aircraft.id)
        if sortie is None:
            return (False, "unknown sortie")
        if sortie.assigned_moa != moa.identifier:
            return (False, "not assigned to this MOA")
        if not self.board.can_enter(moa.identifier, sortie.callsign):
            return (False, "MOA occupied")
        distance = distance_nm(aircraft.state.location, moa.entry.location)
        inside = moa.contains(aircraft.state.location)
        if distance > self.config.weapons_controller_accept_radius_nm and not inside:
            return (False, "too far from entry point")
        if not moa.altitude_in_block(
            aircraft.state.location.altitude,
            self.config.weapons_controller_altitude_margin_ft,
        ):
            return (False, "altitude outside MOA block")
        return (True, "")

    def _weapons_controllers(self, world: World) -> None:
        for aircraft in list(world.aircraft()):
            target = self.handoff.offered_to(aircraft.id)
            if target is None:
                continue
            moa = self.moa_for_controller(target)
            if moa is None:
                continue
            offered_at = self.handoff.offered_at(aircraft.id) or self.now
            if self.now - offered_at < self.config.weapons_controller_accept_delay_s:
                continue
            ok, _reason = self.weapons_controller_can_accept(aircraft, moa)
            if not ok:
                continue

            previous = self.handoff.accept(aircraft.id, target)
            sortie = self.sortie_for(aircraft.id)
            release = self.now + sortie.mission_duration_s
            self.board.occupy(moa.identifier, sortie.callsign, release)
            sortie.status = SortieStatus.WEAPONS_CONTROL
            sortie.occupant_release_time = release

            aircraft.holding = HoldingPattern(
                fix_id=f"{moa.identifier}-C",
                fix=moa.center,
                inbound_course=initial_bearing_deg(
                    aircraft.state.location, moa.center
                ),
                leg_seconds=120.0,
            )
            aircraft.nav_mode = NavMode.HOLD
            aircraft.state.target_altitude = moa.mid_altitude_ft

            self.emit(
                world,
                EventKind.HANDOFF_ACCEPTED,
                source=target,
                callsign=sortie.callsign,
                from_position=previous,
                to_position=target,
                delay_s=round(self.now - offered_at, 1),
            )
            self.emit(
                world,
                EventKind.MISSION_STARTED,
                source=target,
                callsign=sortie.callsign,
                moa=moa.identifier,
                planned_moa=sortie.planned_moa,
                expected_release_time=release,
            )

    def _complete_missions(self, world: World) -> None:
        for moa_id in self.board.moa_ids():
            status = self.board.status(moa_id)
            if status.occupant is None:
                continue
            if status.expected_release_time is None:
                continue
            if self.now < status.expected_release_time:
                continue

            callsign = self.board.release(moa_id)
            sortie = self.sorties.get(callsign)
            moa = self.airspace.moas[moa_id]
            if sortie is not None:
                sortie.status = SortieStatus.COMPLETE
                if sortie.aircraft_id is not None:
                    world.remove_entity(sortie.aircraft_id)
                    self.handoff.remove(sortie.aircraft_id)
            self.emit(
                world,
                EventKind.MISSION_COMPLETED,
                source=moa.controller_position,
                callsign=callsign,
                moa=moa_id,
            )
            self.emit(
                world,
                EventKind.MOA_RELEASED,
                source=moa.controller_position,
                moa=moa_id,
                callsign=callsign,
            )

    def _complete_civil(self, world: World) -> None:
        for flight in self.civil_flights:
            if flight.aircraft_id is None:
                continue
            aircraft = world.get_entity(flight.aircraft_id)
            if not isinstance(aircraft, Aircraft):
                continue
            navigation = aircraft.navigation
            if isinstance(navigation, RouteNavigation) and navigation.completed():
                world.remove_entity(aircraft.id)
                self.handoff.remove(aircraft.id)
                self.emit(
                    world,
                    EventKind.AIRCRAFT_REMOVED,
                    source=ACC_POSITION,
                    callsign=flight.callsign,
                    reason="left sector",
                )

    # ------------------------------------------------------------------
    # Agent-facing actions (used by commands)
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # CDCM / Commit (operations.cdcm)
    # ------------------------------------------------------------------

    def cdcm_responsible(self, sortie: Sortie) -> str | None:
        """The WAO of the departure base does the CDCM."""
        return self.airspace.position_for_base(sortie.base_id)

    def _assess_cdcm(self, sortie: Sortie, aircraft: Aircraft) -> None:
        result = assess_sortie(self, sortie, aircraft, self.now)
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
        Simulated WAOs do the CDCM of their sorties; the trainee's
        overdue CDCM is reported once; commits on lost tracks end.
        """

        for sortie in self.sorties.values():
            if sortie.cdcm_code is not None or sortie.airborne_time is None or sortie.aircraft_id is None:
                continue
            if sortie.status is SortieStatus.COMPLETE or not world.has_entity(sortie.aircraft_id):
                continue
            responsible = self.cdcm_responsible(sortie)
            elapsed = self.now - sortie.airborne_time
            if responsible != self.trainee_position:
                if elapsed >= SIM_CDCM_DELAY_S:
                    self.set_identity(world, sortie.aircraft_id, sortie.cdcm_expected or "A", source=responsible)
            elif elapsed >= CDCM_DUE_S and not sortie.cdcm_overdue_reported:
                sortie.cdcm_overdue_reported = True
                self.emit(world, EventKind.CDCM_OVERDUE, source=responsible, callsign=sortie.callsign,
                          expected=sortie.cdcm_expected, elapsed_s=round(elapsed, 1), responsible=responsible)
        for asset, target in list(self.commits.items()):
            if not world.has_entity(asset) or not world.has_entity(target):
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

    def track_info(self, aircraft: Aircraft) -> TrackInfo:
        sortie = self.sortie_for(aircraft.id)
        return TrackInfo(
            callsign=aircraft.callsign,
            category=aircraft.category.value,
            aircraft_type=aircraft.aircraft_type,
            formation_size=aircraft.formation_size,
            owner=self.handoff.owner(aircraft.id),
            offered_to=self.handoff.offered_to(aircraft.id),
            offered_at=self.handoff.offered_at(aircraft.id),
            nav_mode=aircraft.nav_mode.value,
            holding_fix=aircraft.holding.fix_id if aircraft.holding else None,
            fuel_minutes=aircraft.state.fuel_minutes,
            planned_moa=sortie.planned_moa if sortie else None,
            assigned_moa=sortie.assigned_moa if sortie else None,
            sortie_status=sortie.status.value if sortie else None,
            base_id=sortie.base_id if sortie else None,
            identity=self.identity_of(aircraft.id),
            origin=aircraft.metadata.get("origin"),
            destination=aircraft.metadata.get("destination"),
            sortie_kind=sortie.kind if sortie else None,
            destination_base=sortie.destination_base if sortie else None,
            next_position=self.next_position(aircraft.id) if sortie else None,
            mission_duration_s=sortie.mission_duration_s if sortie else None,
            cdcm_responsible=self.cdcm_responsible(sortie) if sortie else None,
            commit_target=self.callsign_for(self.commits[aircraft.id]) if aircraft.id in self.commits else None,
            track_source="ADSB" if "adsb_hex" in aircraft.metadata else "SIM",
            adsb_hex=aircraft.metadata.get("adsb_hex"),
            report_time=aircraft.metadata.get("adsb_report_time"),
        )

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
