"""
Entity catalogue of the World (ontology 01).

Every entity has a stable, readable identity "<Kind>:<key>":

    Physical       Airport:RKTN  Runway:RKTN/13R-31L  Waypoint:MOA10-E
                   Aircraft:<uuid>  (the radar track, world.entities)
    Agent          Controller:WAO6  Controller:DEP-DAEGU  Controller:WC-MOA 10
                   Agent:HUMAN@WAO6  Agent:RuleBasedWAO@WAO6  Agent:SIM
                   Pilot:FALCON A
    Logical        Flight:FALCON A  Airspace:MOA 10  Airspace:KADIZ
                   Sector:WAO6  Route:KAL123
    Environmental  Wind:DAEGU

Aircraft keep living in world.entities (they carry kinematic state);
the catalogue holds the other entities and the Flights
(knowledge.flight), kept in step with the operations each relationship
update (runtime.relationships), from the core's data only (phase
0-6b2). Routes and the waypoints of a route, a leg or a holding are
named by the simulated world's relationships (Route:KAL123,
Waypoint:...) and not catalogued.

Controller vs Agent: a Controller is the control position (its
responsibility and authority); the Agent is who staffs it - the
trainee (HUMAN), the AI controller (RuleBasedWAO) or the simulated
ATC environment (SIM: ghost WAOs, departure, approach, weapons
controllers, ACC). Pilots fly the flights (pilot + autopilot are
simulated by the flight model).

Lifecycle (ontology 01 §6): Active -> Inactive -> Removed; flights
follow their FlightPhase.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, NamedTuple
from uuid import UUID

from knowledge.flight import Flight, FlightKind, FlightPhase

CATEGORIES = ("Physical", "Agent", "Logical", "Operational", "Environmental")
CATEGORY_OF = {
    "Airport": "Physical", "Runway": "Physical", "Waypoint": "Physical", "Aircraft": "Physical",
    "Controller": "Agent", "Agent": "Agent", "Pilot": "Agent",
    "Flight": "Logical", "Airspace": "Logical", "Sector": "Logical", "Route": "Logical",
    "Wind": "Environmental",
}
SIM_AGENT = "Agent:SIM"


def ref(kind: str, key: Any) -> str:
    return f"{kind}:{key}"


class FlightRef(NamedTuple):
    entity_id: str
    callsign: str
    kind: FlightKind
    phase: FlightPhase
    aircraft_id: UUID | None


class FlightRefs(NamedTuple):
    flights: list[FlightRef]
    by_aircraft: dict[UUID, str]          # aircraft id -> Flight entity id (its last linked flight)


@dataclass(slots=True)
class CatalogEntry:
    entity_id: str
    kind: str
    name: str = ""
    attributes: dict[str, Any] = field(default_factory=dict)
    lifecycle: str = "Active"
    static: bool = True

    @property
    def category(self) -> str:
        return CATEGORY_OF.get(self.kind, "Logical")

    def to_record(self) -> dict[str, Any]:
        return {"id": self.entity_id, "kind": self.kind, "category": self.category,
                "name": self.name, "lifecycle": self.lifecycle, **self.attributes}


@dataclass
class EntityCatalog:
    entries: dict[str, CatalogEntry] = field(default_factory=dict)
    flights: dict[str, Flight] = field(default_factory=dict)
    # base id -> Airport entity id
    airport_of_base: dict[str, str] = field(default_factory=dict)
    _flight_by_aircraft: dict[UUID, str] = field(default_factory=dict)
    _flight_by_plan: dict[int, str] = field(default_factory=dict)
    built: bool = False

    def clear(self) -> None:
        self.entries.clear()
        self.flights.clear()
        self.airport_of_base.clear()
        self._flight_by_aircraft.clear()
        self._flight_by_plan.clear()
        self.built = False

    # -- access -----------------------------------------------------------

    def ensure(self, kind: str, key: Any, name: str = "", static: bool = True, **attributes) -> str:
        entity_id = ref(kind, key)
        if entity_id not in self.entries:
            self.entries[entity_id] = CatalogEntry(entity_id, kind, name or str(key), attributes, static=static)
        return entity_id

    def get(self, entity_id: str):
        if entity_id.startswith("Flight:"):
            return self.flights.get(entity_id[len("Flight:"):])
        return self.entries.get(entity_id)

    def of_kind(self, kind: str) -> list[CatalogEntry]:
        return [e for e in self.entries.values() if e.kind == kind]

    def flight_for(self, aircraft_id: UUID) -> Flight | None:
        key = self._flight_by_aircraft.get(aircraft_id)
        return self.flights.get(key) if key else None

    def airport(self, code: str | None) -> str | None:
        """Airport entity id for a base id or ICAO code (if catalogued)."""
        if not code:
            return None
        if code in self.airport_of_base:
            return self.airport_of_base[code]
        entity_id = ref("Airport", code)
        return entity_id if entity_id in self.entries else None

    # -- static world -----------------------------------------------------

    def build(self, operations) -> None:
        """Airports, runways, airspace, sectors, fixes and control positions."""

        from operations.data.korea_mcrc import approach_position
        from operations.operations import ACC_POSITION, departure_position

        airspace = operations.airspace
        chart = airspace.chart
        if chart is not None:
            for icao, aerodrome in sorted(chart.aerodromes.items()):
                self.ensure("Airport", icao, aerodrome.name, icao=icao,
                            lat=round(aerodrome.location.latitude, 5), lon=round(aerodrome.location.longitude, 5))
        for base_id, base in sorted(airspace.bases.items()):
            key = base.icao or base_id
            entity_id = self.ensure("Airport", key, base.name, icao=base.icao,
                                    lat=round(base.location.latitude, 5), lon=round(base.location.longitude, 5))
            entry = self.entries[entity_id]
            entry.attributes.update(base=base_id, military=True, wao=base.wao_position)
            self.airport_of_base[base_id] = entity_id
            aerodrome = operations.aerodrome_for(base_id)
            for runway in getattr(aerodrome, "runways", []) or []:
                self.ensure("Runway", f"{key}/{runway.le_ident}-{runway.he_ident}",
                            length_ft=runway.length_ft, airport=entity_id)
            self.ensure("Controller", departure_position(base_id), role="DEPARTURE", airport=entity_id)
            self.ensure("Controller", approach_position(base_id), role="APPROACH", airport=entity_id)
            self.ensure("Wind", base_id, airport=entity_id)
        for position_id, position in sorted(airspace.wao_positions.items()):
            self.ensure("Sector", position_id, position.name, bases=list(position.base_ids))
            self.ensure("Controller", position_id, position.name, role="WAO")
        for moa_id, moa in sorted(airspace.moas.items()):
            self.ensure("Airspace", moa_id, moa.name, type=moa.kind, floor_ft=moa.floor_ft,
                        ceiling_ft=moa.ceiling_ft)
            self.ensure("Controller", moa.controller_position,
                        role="TEST_AREA" if moa.kind == "TEST" else "WEAPONS_CONTROL")
            for fix in (moa.entry, moa.holding_fix):
                if fix is not None:
                    self.ensure("Waypoint", fix.identifier, lat=round(fix.location.latitude, 5),
                                lon=round(fix.location.longitude, 5))
        for zone in operations.adiz_zones:
            self.ensure("Airspace", zone.name, zone.name, type="ADIZ", country=zone.country)
        self.ensure("Controller", ACC_POSITION, role="ACC")
        self.ensure("Agent", "SIM", "simulated ATC environment", type="SCRIPTED")
        self.built = True

    # -- flights ----------------------------------------------------------

    def _add_flight(self, flight: Flight, plan, tick: int) -> Flight:
        key = flight.callsign
        if key in self.flights:
            key = f"{flight.callsign}#{len(self.flights)}"
            flight.callsign = key
        flight.plan = plan
        flight.set_phase(flight.phase, tick)
        self.flights[key] = flight
        if plan is not None:
            self._flight_by_plan[id(plan)] = key
        return flight

    def _link(self, flight: Flight, aircraft_id: UUID | None) -> None:
        if aircraft_id is not None and flight.aircraft_id is None:
            flight.aircraft_id = aircraft_id
        if aircraft_id is not None:
            self._flight_by_aircraft[aircraft_id] = flight.callsign
            self.ensure("Pilot", flight.callsign, static=False)

    def sync_flights(self, operations, tick: int) -> None:
        """
        The flights and their phases from the core's own data (phase
        0-6b2, T18): the sortie schedule, the civil flight plans, the
        live ADS-B flights it tracks, whether it holds each flight as
        flying (Operations.flight_known) and its cleared holding
        (flight data). Reads nothing of the simulated aircraft.
        """

        def plan_flight(plan):
            key = self._flight_by_plan.get(id(plan))
            return self.flights.get(key) if key else None

        for sortie in operations.sorties.values():
            flight = plan_flight(sortie)
            if flight is None:
                destination = sortie.destination_base if sortie.kind == "TRANSIT" else sortie.base_id
                flight = self._add_flight(Flight(
                    callsign=sortie.callsign, kind=FlightKind.SORTIE, aircraft_type=sortie.aircraft_type,
                    formation_size=sortie.formation_size, origin=sortie.base_id, destination=destination,
                    sortie_kind=sortie.kind, planned_time=sortie.takeoff_time,
                ), sortie, tick)
            flight.mission_area = sortie.assigned_moa if sortie.kind != "TRANSIT" else None
            self._link(flight, sortie.aircraft_id)
            flight.set_phase(self._sortie_phase(sortie, operations), tick)

        for civil in operations.civil_flights:
            flight = plan_flight(civil)
            if flight is None:
                flight = self._add_flight(Flight(
                    callsign=civil.callsign, kind=FlightKind.CIVIL, aircraft_type=civil.aircraft_type,
                    origin=civil.origin, destination=civil.destination, planned_time=civil.spawn_time,
                ), civil, tick)
            self._link(flight, civil.aircraft_id)
            if not civil.spawned:
                phase = FlightPhase.SCHEDULED
            else:
                phase = FlightPhase.ENROUTE if operations.flight_known(civil.aircraft_id) else FlightPhase.COMPLETED
            flight.set_phase(phase, tick)

        for adsb in operations.adsb:
            if adsb.flight_id in self._flight_by_aircraft:
                continue
            flight = self._add_flight(Flight(
                callsign=adsb.callsign, kind=FlightKind.LIVE, aircraft_type=adsb.aircraft_type,
                origin=adsb.origin, destination=adsb.destination, phase=FlightPhase.ENROUTE,
            ), None, tick)
            self._link(flight, adsb.flight_id)
        for flight in self.flights.values():
            if flight.kind is FlightKind.LIVE and not operations.flight_known(flight.aircraft_id):
                flight.set_phase(FlightPhase.COMPLETED, tick)

        for flight in self.flights.values():
            pilot = self.entries.get(ref("Pilot", flight.callsign))
            if pilot is not None:
                pilot.lifecycle = "Inactive" if flight.phase is FlightPhase.COMPLETED else "Active"

    @staticmethod
    def _sortie_phase(sortie, operations) -> FlightPhase:
        status = sortie.status.value
        if status == "COMPLETE":
            return FlightPhase.COMPLETED
        if status == "SCHEDULED":
            return FlightPhase.SCHEDULED if sortie.aircraft_id is None else FlightPhase.DEPARTURE
        if sortie.aircraft_id is None or not operations.flight_known(sortie.aircraft_id):
            return FlightPhase.COMPLETED
        if status == "DEPARTURE":
            return FlightPhase.DEPARTURE
        if status == "WAO":
            record = operations.flight_store.get(sortie.aircraft_id)
            return FlightPhase.HOLDING if record is not None and record.nav == "HOLD" else FlightPhase.ENROUTE
        if status == "WEAPONS_CONTROL":
            return FlightPhase.MISSION
        return FlightPhase.RECOVERY      # HANDED_OFF (transit)

    def flight_refs(self) -> FlightRefs:
        """
        The flights as the core lists them (entity id, phase, aircraft):
        what the simulator side's relationships (holdsAt, navigatesTo,
        conflictsWith ...) name their flights by. Copies, so the
        receiver holds no core object.
        """

        return FlightRefs(
            flights=[FlightRef(f.entity_id, f.callsign, f.kind, f.phase, f.aircraft_id)
                     for f in self.flights.values()],
            by_aircraft={aircraft_id: ref("Flight", key) for aircraft_id, key in self._flight_by_aircraft.items()},
        )

    # -- records ----------------------------------------------------------

    def static_records(self) -> list[dict[str, Any]]:
        return [e.to_record() for _k, e in sorted(self.entries.items()) if e.static]

    def flight_records(self) -> list[dict[str, Any]]:
        """Flights other than not-yet-spawned civil traffic."""
        return [
            f.to_record() for _k, f in sorted(self.flights.items())
            if not (f.kind is FlightKind.CIVIL and f.phase is FlightPhase.SCHEDULED)
        ]
