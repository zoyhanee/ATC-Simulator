"""
Relationships between World entities (ontology 02).

A Relationship is a directed, stateful, time-dependent triple

    subject --predicate--> object      state, since, until

kept in a RelationshipGraph. The graphs are derived every update
interval (4 s, the radar sweep), the core's from its own data and the
simulated world's from the aircraft, and therefore reproduced exactly
by deterministic replay; the events that change each relationship are
listed in docs/ontology/02.

Two graphs (phase 0-6b2, docs/architecture/21 T18), one per part of the
session record, each kept in its side's World (phase 0-6c5b: the core's
world and the simulated world in a session): relationships
(CoreRelationships) holds what the operational core knows - the structural relationships, staffing and the
flights' plans, MOAs, commits, pilots, aircraft and controlling
positions; truth_relationships (TruthRelationships) holds what
only the simulated world shows - locatedIn, holdsAt, navigatesTo,
follows / Route contains and conflictsWith. Their keys never overlap,
so the session log's relationships are the two record lists joined in
key order (recording.merge).

Predicates
----------
Structural (static)
    Controller  responsibleFor  Sector | Airport | Airspace
    Sector      contains        Airport
    Airport     hasRunway       Runway
    Airspace    hasEntryPoint   Waypoint
    Airspace    hasHoldingFix   Waypoint
    Wind        affects         Airport
Operational (dynamic)
    Agent       staffs          Controller   (HUMAN / AI / SIM)
    Pilot       flies           Flight
    Flight      operates        Aircraft
    Controller  controls        Flight       Active = owner,
                                             Assigned = hand-off offered
    Flight      departsFrom     Airport      Planned / Active
    Flight      arrivesAt       Airport      Planned / Active
    Flight      assignedTo      Airspace     MOA / test area:
                                             Assigned, Suspended (holding),
                                             Active (mission), ended
                                             Completed / Cancelled (reassigned)
    Flight      navigatesTo     Waypoint     direct-to fix
    Flight      holdsAt         Waypoint
    Flight      follows         Route        civil route
    Route       contains        Waypoint
    Aircraft    locatedIn       Sector | Airspace (MOA block, ADIZ)
    Flight      conflictsWith   Flight       Active (separation lost) /
                                             Predicted (STCA)
    Flight      committedTo     Flight       Active (Commit of a CDCM I
                                             asset against a target)

States: Planned, Assigned, Active, Suspended, Predicted; an ended
relationship keeps its last state as Completed or Cancelled with
`until`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from knowledge.flight import FlightPhase
from runtime.entity_catalog import SIM_AGENT, EntityCatalog, FlightRefs, ref

UPDATE_INTERVAL_S = 4.0
MAX_ENDED = 5000

PREDICATES = {
    "responsibleFor": ("Controller", "Sector|Airport|Airspace"),
    "contains": ("Sector|Route", "Airport|Waypoint"),
    "hasRunway": ("Airport", "Runway"),
    "hasEntryPoint": ("Airspace", "Waypoint"),
    "hasHoldingFix": ("Airspace", "Waypoint"),
    "affects": ("Wind", "Airport"),
    "staffs": ("Agent", "Controller"),
    "flies": ("Pilot", "Flight"),
    "operates": ("Flight", "Aircraft"),
    "controls": ("Controller", "Flight"),
    "departsFrom": ("Flight", "Airport"),
    "arrivesAt": ("Flight", "Airport"),
    "assignedTo": ("Flight", "Airspace"),
    "navigatesTo": ("Flight", "Waypoint"),
    "holdsAt": ("Flight", "Waypoint"),
    "follows": ("Flight", "Route"),
    "locatedIn": ("Aircraft", "Sector|Airspace"),
    "conflictsWith": ("Flight", "Flight"),
    "committedTo": ("Flight", "Flight|Aircraft"),
}


@dataclass(slots=True)
class Relationship:
    subject: str
    predicate: str
    object: str
    state: str
    since_tick: int
    since_time: float
    until_tick: int | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    static: bool = False

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.subject, self.predicate, self.object)

    def to_record(self) -> dict[str, Any]:
        record = {"s": self.subject, "p": self.predicate, "o": self.object,
                  "state": self.state, "since": self.since_tick}
        if self.until_tick is not None:
            record["until"] = self.until_tick
        if self.attributes:
            record.update(self.attributes)
        return record


@dataclass
class RelationshipGraph:
    active: dict[tuple, Relationship] = field(default_factory=dict)
    ended: list[Relationship] = field(default_factory=list)
    interval_s: float = UPDATE_INTERVAL_S
    _next: float = 0.0
    _tick: int = -1

    def clear(self) -> None:
        self.active.clear()
        self.ended.clear()
        self._next = 0.0
        self._tick = -1

    # -- queries ----------------------------------------------------------

    def find(self, subject: str | None = None, predicate: str | None = None,
             object: str | None = None, state: str | None = None) -> list[Relationship]:
        return [
            r for r in self.active.values()
            if (subject is None or r.subject == subject)
            and (predicate is None or r.predicate == predicate)
            and (object is None or r.object == object)
            and (state is None or r.state == state)
        ]

    def objects(self, subject: str, predicate: str) -> list[str]:
        return sorted(r.object for r in self.find(subject=subject, predicate=predicate))

    def subjects(self, predicate: str, object: str) -> list[str]:
        return sorted(r.subject for r in self.find(predicate=predicate, object=object))

    def of(self, entity_id: str) -> list[Relationship]:
        return [r for r in self.active.values() if entity_id in (r.subject, r.object)]

    def history(self, entity_id: str) -> list[Relationship]:
        return [r for r in self.ended if entity_id in (r.subject, r.object)]

    def records(self, static: bool | None = False) -> list[dict[str, Any]]:
        rels = [r for r in self.active.values() if static is None or r.static == static]
        return [r.to_record() for r in sorted(rels, key=lambda r: r.key)]

    # -- update -----------------------------------------------------------

    def maybe_update(self, engine) -> bool:
        if engine.time + 1e-9 < self._next:
            return False
        while self._next <= engine.time + 1e-9:
            self._next += self.interval_s
        self.update(engine)
        return True

    def update(self, engine) -> None:
        if not self._has_session(engine):
            return
        tick, time = engine.clock.tick, engine.clock.time
        if tick == self._tick:
            return
        self._tick = tick
        desired: dict[tuple, tuple[str, dict, bool]] = {}

        def want(s, p, o, state="Active", static=False, **attrs):
            if s and o:
                desired[(s, p, o)] = (state, attrs, static)

        self._build(engine, want)
        self._apply(desired, tick, time)

    @staticmethod
    def _has_session(engine) -> bool:
        """The graph is built for a session's operations (the core's here)."""
        return engine.world.operations is not None

    def _build(self, engine, want) -> None:
        raise NotImplementedError

    def _apply(self, desired, tick, time) -> None:
        for key, (state, attrs, static) in desired.items():
            rel = self.active.get(key)
            if rel is None:
                self.active[key] = Relationship(*key, state=state, since_tick=tick, since_time=round(time, 3),
                                                attributes=attrs, static=static)
            else:
                rel.state = state
                rel.attributes = attrs
        for key in [k for k in self.active if k not in desired]:
            rel = self.active.pop(key)
            rel.until_tick = tick
            rel.state = self._end_state(rel)
            self.ended.append(rel)
        if len(self.ended) > MAX_ENDED:
            del self.ended[: len(self.ended) - MAX_ENDED]

    def _end_state(self, rel: Relationship) -> str:
        return "Completed"


@dataclass
class CoreRelationships(RelationshipGraph):
    """
    What the operational core knows (phase 0-6b2, T18): the static
    world, who staffs each position, the flights (from the catalog the
    core keeps), their plans, MOAs, commits, pilots, aircraft and
    controlling positions. Reads nothing of the simulated aircraft.
    """

    _catalog: EntityCatalog | None = field(default=None, repr=False, compare=False)

    def clear(self) -> None:
        super().clear()
        self._catalog = None

    def _build(self, engine, want) -> None:
        world = engine.world
        operations = world.operations
        catalog: EntityCatalog = world.catalog
        self._catalog = catalog
        if not catalog.built:
            catalog.build(operations)
        catalog.sync_flights(operations, engine.clock.tick)
        self._structural(catalog, operations, want)
        self._staffing(engine, catalog, operations, want)
        self._flights(catalog, operations, want)

    def _end_state(self, rel: Relationship) -> str:
        catalog = self._catalog
        if rel.predicate == "assignedTo" and catalog is not None:
            flight = catalog.get(rel.subject)
            if flight is not None and flight.mission_area and ref("Airspace", flight.mission_area) != rel.object:
                return "Cancelled"            # MOA reassigned
        if rel.predicate == "controls" and rel.state == "Assigned":
            return "Cancelled"                # offer withdrawn
        return "Completed"

    # -- builders ---------------------------------------------------------

    @staticmethod
    def _structural(catalog: EntityCatalog, operations, want) -> None:
        from operations.data.korea_mcrc import approach_position
        from operations.operations import departure_position

        airspace = operations.airspace
        for position_id, position in airspace.wao_positions.items():
            want(ref("Controller", position_id), "responsibleFor", ref("Sector", position_id), static=True)
            for base_id in position.base_ids:
                want(ref("Sector", position_id), "contains", catalog.airport(base_id), static=True)
        for base_id in airspace.bases:
            airport = catalog.airport(base_id)
            want(ref("Controller", departure_position(base_id)), "responsibleFor", airport, static=True)
            want(ref("Controller", approach_position(base_id)), "responsibleFor", airport, static=True)
            want(ref("Wind", base_id), "affects", airport, static=True)
        for entry in catalog.of_kind("Runway"):
            want(entry.attributes.get("airport"), "hasRunway", entry.entity_id, static=True)
        for moa_id, moa in airspace.moas.items():
            area = ref("Airspace", moa_id)
            want(ref("Controller", moa.controller_position), "responsibleFor", area, static=True)
            if moa.entry is not None:
                want(area, "hasEntryPoint", ref("Waypoint", moa.entry.identifier), static=True)
            if moa.holding_fix is not None:
                want(area, "hasHoldingFix", ref("Waypoint", moa.holding_fix.identifier), static=True)

    @staticmethod
    def _staffing(engine, catalog: EntityCatalog, operations, want) -> None:
        operators = getattr(engine, "operators", {})
        for entry in catalog.of_kind("Controller"):
            position = entry.entity_id[len("Controller:"):]
            agent = operators.get(position)
            if agent is None:
                want(SIM_AGENT, "staffs", entry.entity_id, static=entry.static)
            else:
                kind = "HUMAN" if agent.startswith("HUMAN@") else "AI"
                want(catalog.ensure("Agent", agent, static=False, type=kind), "staffs", entry.entity_id)

    @staticmethod
    def _flights(catalog: EntityCatalog, operations, want) -> None:
        handoff = operations.handoff
        for flight in catalog.flights.values():
            phase = flight.phase
            if phase is FlightPhase.COMPLETED:
                continue
            fid = flight.entity_id
            scheduled = phase is FlightPhase.SCHEDULED
            if scheduled and flight.kind.value != "SORTIE":
                continue
            plan_state = "Planned" if scheduled else "Active"
            want(fid, "departsFrom", catalog.airport(flight.origin), plan_state)
            if flight.destination and flight.destination != flight.origin:
                want(fid, "arrivesAt", catalog.airport(flight.destination), plan_state)
            if flight.mission_area:
                state = {FlightPhase.HOLDING: "Suspended", FlightPhase.MISSION: "Active"}.get(phase, "Assigned")
                want(fid, "assignedTo", ref("Airspace", flight.mission_area), state)
            aircraft_id = flight.aircraft_id
            if scheduled or aircraft_id is None or not operations.flight_known(aircraft_id):
                continue
            want(fid, "operates", ref("Aircraft", aircraft_id))
            target = operations.commits.get(aircraft_id)
            if target is not None:
                target_flight = catalog.flight_for(target)
                want(fid, "committedTo", target_flight.entity_id if target_flight else ref("Aircraft", target))
            want(ref("Pilot", flight.callsign), "flies", fid)
            owner = handoff.owner(aircraft_id)
            if owner:
                want(catalog.ensure("Controller", owner, static=False), "controls", fid, "Active")
            offered = handoff.offered_to(aircraft_id)
            if offered:
                want(catalog.ensure("Controller", offered, static=False), "controls", fid, "Assigned")


@dataclass
class TruthRelationships(RelationshipGraph):
    """
    What only the simulated world shows (phase 0-6b2, T18): where each
    aircraft is (locatedIn), what it is flying (holdsAt, navigatesTo,
    follows a route) and separation (conflictsWith). The flights are
    named as the core lists them (EntityCatalog.flight_refs) and the
    predicted conflicts are the core's STCA alerts: the two things this
    side reads from the core, through the simulator's view of it
    (sim.core_view.CoreView, phase 0-6b4a; the core's state handed over
    at the end of the tick, phase 0-6c2). conflictsWith keeps both states in one graph, so
    a predicted conflict that becomes a loss of separation keeps its
    `since`.
    """

    @staticmethod
    def _has_session(engine) -> bool:
        """The simulator's operations of a session (phase 0-6c4a: not the core's)."""
        return engine.operations is not None

    def _build(self, engine, want) -> None:
        world, operations = engine.world, engine.operations
        core = operations.core
        refs = core.flight_refs()
        self._flights(world, refs, want)
        self._locations(world, operations, want)
        self._conflicts(engine, refs, core.stca_alerts(), want)

    @staticmethod
    def _flights(world, refs: FlightRefs, want) -> None:
        for flight in refs.flights:
            phase = flight.phase
            if phase in (FlightPhase.COMPLETED, FlightPhase.SCHEDULED, FlightPhase.MISSION):
                continue                      # MISSION: weapons control / test area
            if flight.aircraft_id is None:
                continue
            aircraft = world.get_entity(flight.aircraft_id)
            if aircraft is None:
                continue
            fid = flight.entity_id
            if aircraft.holding is not None and aircraft.nav_mode.value == "HOLD":
                want(fid, "holdsAt", ref("Waypoint", aircraft.holding.fix_id))
                continue
            navigation = aircraft.navigation
            if navigation is None or not hasattr(navigation, "current_leg"):
                continue
            if navigation.completed():
                continue
            route = getattr(navigation, "route", None)
            if flight.kind.value == "CIVIL" and route is not None:
                route_id = ref("Route", flight.callsign)
                want(fid, "follows", route_id)
                for leg in route.legs:
                    end = getattr(leg, "end", None)
                    if end is not None and getattr(end, "identifier", ""):
                        want(route_id, "contains", ref("Waypoint", end.identifier))
            leg = navigation.current_leg()
            end = getattr(leg, "end", None) if leg is not None else None
            if end is not None and getattr(end, "identifier", ""):
                want(fid, "navigatesTo", ref("Waypoint", end.identifier))

    @staticmethod
    def _locations(world, operations, want) -> None:
        from operations.adiz import zones_at
        from operations.data.korea_mcrc import sector_of

        airspace = operations.airspace
        boxes = []
        for moa_id, moa in airspace.moas.items():
            lats = [p[0] for p in moa.polygon]
            lons = [p[1] for p in moa.polygon]
            boxes.append((min(lats), max(lats), min(lons), max(lons), moa_id, moa))
        for aircraft in world.aircraft():
            location = aircraft.state.location
            subject = ref("Aircraft", aircraft.id)
            sector = sector_of(airspace, location)
            if sector:
                want(subject, "locatedIn", ref("Sector", sector))
            lat, lon = location.latitude, location.longitude
            for lat0, lat1, lon0, lon1, moa_id, moa in boxes:
                if lat0 <= lat <= lat1 and lon0 <= lon <= lon1 and moa.contains(location) \
                        and moa.altitude_in_block(location.altitude):
                    want(subject, "locatedIn", ref("Airspace", moa_id))
            for zone in zones_at(operations.adiz_zones, location):
                want(subject, "locatedIn", ref("Airspace", zone.name))

    @staticmethod
    def _conflicts(engine, refs: FlightRefs, alerts: list, want) -> None:
        def flight_id(aircraft_id):
            return refs.by_aircraft.get(aircraft_id) or ref("Aircraft", aircraft_id)

        def pair(a, b):
            x, y = sorted((flight_id(a), flight_id(b)))
            return x, y

        for conflict in alerts:
            x, y = pair(conflict.first_aircraft_id, conflict.second_aircraft_id)
            want(x, "conflictsWith", y, "Predicted", time_to_los_s=round(conflict.time_to_los_s))
        for conflict in getattr(engine, "last_conflicts", []) or []:
            x, y = pair(conflict.first_aircraft_id, conflict.second_aircraft_id)
            want(x, "conflictsWith", y, "Active")
