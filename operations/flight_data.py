"""
Flight data as contract messages (phase 0-2 slice C3,
docs/architecture/21_phase0_engine_split.md).

The core's flight strips (hand-off owner / offer, sortie phase and MOAs,
identity, CDCM responsibility, commit) and MOA board as `FlightStrip` and
`MoaState` (interfaces/atc.idl):

* `strip_for` / `moa_state` build the messages from the operational
  state;
* `Operations.track_info` (radar data block, agent observation) takes
  its flight-data fields from `strip_for` through `strip_fields`, so
  what the console and the agent see already goes through the contract;
* `FlightDataPublisher` publishes the strips, the board and (phase 0-4d)
  each base's runway in use and surface wind (`AerodromeState`) on the
  engine bus at the end of every tick, a message only when its content
  changed (keyed topics, like DDS instances).

Everything on a strip is the core's own data (phase 0-3e): the sortie
or civil flight plan (type, formation, origin / destination), the core
flight data (nav mode, cleared values, fuel; 0-3b, T15) and, for live
ADS-B traffic, the core's ADS-B flight (operations.adsb: the feed's
aircraft type, the route lookup's origin / destination). The core holds
no clearance for an ADS-B flight: its strip shows it on its reported
track (HEADING) with no cleared values. Strips are published for the
flights the core manages (a hand-off owner, not ended), not for the
simulated aircraft. When a flight leaves that set (ended, or no longer
owned) its strip instance is disposed (phase 0-4), so a console drops it.
"""

from __future__ import annotations

from uuid import UUID

from bus import topics, v1
from operations.sortie import SortieStatus

STATUS = {
    SortieStatus.SCHEDULED: v1.FlightStatus.FS_SCHEDULED,
    SortieStatus.DEPARTURE: v1.FlightStatus.FS_DEPARTURE,
    SortieStatus.WAO: v1.FlightStatus.FS_WAO,
    SortieStatus.WEAPONS_CONTROL: v1.FlightStatus.FS_WEAPONS_CONTROL,
    SortieStatus.HANDED_OFF: v1.FlightStatus.FS_HANDED_OFF,
    SortieStatus.COMPLETE: v1.FlightStatus.FS_COMPLETE,
}
SORTIE_STATUS = {code: status for status, code in STATUS.items()}
KIND = {"MOA": v1.FlightKind.KIND_MOA, "TEST": v1.FlightKind.KIND_TEST, "TRANSIT": v1.FlightKind.KIND_TRANSIT}
SORTIE_KIND = {code: kind for kind, code in KIND.items()}
NAV = {"LNAV": v1.NavMode.NAV_LNAV, "HEADING": v1.NavMode.NAV_HEADING, "HOLD": v1.NavMode.NAV_HOLD}
NAV_CODE = {code: nav for nav, code in NAV.items()}


NO_CLEARANCE = v1.ClearedValues(
    heading_deg=None, turn_direction=v1.TurnDirection.TURN_SHORTEST, altitude_ft=None, speed_kt=None, mach=None,
    vertical_speed_fpm=None, cruise_speed=False, direct_to="", holding_fix="",
)


def civil_plan_of(ops, flight_id: UUID):
    """The civil flight plan (operations.CivilFlight) a flight was activated from, or None."""
    return next((f for f in ops.civil_flights if f.aircraft_id == flight_id), None)


def strip_for(ops, flight_id: UUID) -> v1.FlightStrip:
    """The flight strip of a flight the core knows (sortie, civil flight plan or ADS-B flight), from its own data."""
    sortie = ops.sortie_for(flight_id)
    plan = civil_plan_of(ops, flight_id) if sortie is None else None
    adsb = ops.adsb.get(flight_id) if sortie is None and plan is None else None
    commit = ops.commits.get(flight_id)
    record = ops.flight_store.get(flight_id)
    if sortie is not None:
        # a transit sortie files its destination airfield (ICAO); others return to base
        base = ops.airspace.bases.get(sortie.destination_base) if sortie.kind == "TRANSIT" else None
        aircraft_type, origin, destination = sortie.aircraft_type, "", base.icao if base is not None else ""
    elif plan is not None:
        aircraft_type, origin, destination = plan.aircraft_type, plan.origin or "", plan.destination or ""
    elif adsb is not None:
        aircraft_type, origin, destination = adsb.aircraft_type, adsb.origin or "", adsb.destination or ""
    else:
        aircraft_type, origin, destination = "", "", ""
    if record is not None:
        nav = record.nav
    else:
        nav = "HEADING" if adsb is not None else "LNAV"
    strip = v1.FlightStrip(
        callsign=ops.callsign_for(flight_id),
        category=v1.Category.CAT_MILITARY if sortie is not None else v1.Category.CAT_CIVIL,
        kind=KIND[sortie.kind] if sortie is not None else v1.FlightKind.KIND_CIVIL,
        aircraft_type=aircraft_type or "",
        formation_size=sortie.formation_size if sortie is not None else 1,
        base_id=sortie.base_id if sortie is not None else "",
        # a flight without a sortie has no phase (FS_SCHEDULED, not read back)
        status=STATUS[sortie.status] if sortie is not None else v1.FlightStatus.FS_SCHEDULED,
        identity=ops.identity_of(flight_id),
        ssr_code=None,
        track_number=None,
        owner=ops.handoff.owner(flight_id) or "",
        offered_to=ops.handoff.offered_to(flight_id),
        offered_at_s=ops.handoff.offered_at(flight_id),
        next_position=ops.next_position(flight_id) if sortie is not None else None,
        nav_mode=NAV[nav],
        cleared=record.cleared_values() if record is not None else NO_CLEARANCE,
        planned_moa=sortie.planned_moa if sortie is not None else "",
        assigned_moa=sortie.assigned_moa if sortie is not None else "",
        takeoff_time_s=sortie.takeoff_time if sortie is not None else 0.0,
        airborne_time_s=sortie.airborne_time if sortie is not None else None,
        mission_duration_s=sortie.mission_duration_s if sortie is not None else 0.0,
        eta_moa_entry_s=None,
        eta_arrival_s=None,
        destination_base=sortie.destination_base if sortie is not None else None,
        origin=origin,
        destination=destination,
        cdcm_responsible=ops.cdcm_responsible(sortie) if sortie is not None else None,
        commit_target=ops.callsign_for(commit) if commit is not None else None,
        # whole minutes: the strip changes once a minute, not every tick
        fuel_minutes=None if record is None or record.fuel_min is None else float(round(record.fuel_min)),
        identity_manual=flight_id in ops.manual_identities,
    )
    return strip


def strip_fields(strip: v1.FlightStrip) -> dict:
    """The core's flight-data fields of operations.TrackInfo, read back from a strip."""
    sortie = strip.kind != v1.FlightKind.KIND_CIVIL
    return {
        "owner": strip.owner or None,
        "offered_to": strip.offered_to,
        "offered_at": strip.offered_at_s,
        "identity": strip.identity,
        "commit_target": strip.commit_target,
        "planned_moa": strip.planned_moa if sortie else None,
        "assigned_moa": strip.assigned_moa if sortie else None,
        "sortie_status": SORTIE_STATUS[strip.status].value if sortie else None,
        "base_id": strip.base_id if sortie else None,
        "sortie_kind": SORTIE_KIND[strip.kind] if sortie else None,
        "destination_base": strip.destination_base if sortie else None,
        "next_position": strip.next_position if sortie else None,
        "mission_duration_s": strip.mission_duration_s if sortie else None,
        "cdcm_responsible": strip.cdcm_responsible if sortie else None,
    }


def aerodrome_state(ops, base_id: str) -> v1.AerodromeState:
    """A base's active runway and surface wind (phase 0-4d): the runway's shape is chart data."""
    state = ops.runways[base_id]
    base = ops.airspace.bases.get(base_id)
    return v1.AerodromeState(
        base_id=base_id,
        icao=(base.icao or "") if base is not None else "",
        active_runway=state.active.label if state.active is not None else "",
        manual=state.manual,
        wind_direction_deg=float(state.wind.direction_deg),
        wind_speed_kt=float(state.wind.speed_kt),
    )


def moa_state(ops, moa_id: str) -> v1.MoaState:
    status = ops.board.status(moa_id)
    return v1.MoaState(
        moa_id=moa_id,
        active=status.active,
        occupant=status.occupant,
        expected_release_s=status.expected_release_time,
        reserved_by=list(status.reserved_by),
    )


class FlightDataPublisher:
    """Publishes changed strips, MOA states and runways once per tick (end of the tick)."""

    def __init__(self, operations):
        self.ops = operations
        self._last: dict[tuple[str, str], object] = {}
        self.published = 0
        self.disposed = 0

    def publish(self, world, bus) -> None:
        if bus is None:
            return
        self.publish_aerodromes(bus)
        self.publish_ended(bus)
        if not (bus.has_readers(topics.FLIGHT_STRIPS) or bus.has_readers(topics.MOA_BOARD)):
            # nobody reads: skip building the messages; a reader joining later gets everything again
            # (the instances published so far end, so a writer keeping them for late readers - DDS
            # TRANSIENT_LOCAL - holds no strip of a flight that ends meanwhile)
            self.withdraw(bus, keep=(topics.AERODROMES, topics.FLIGHT_ENDED))
            return
        ops = self.ops
        for moa_id in ops.board.moa_ids():
            self._publish(bus, topics.MOA_BOARD, moa_id, moa_state(ops, moa_id))
        current = set()
        for flight_id in ops.handoff.owners():
            if ops.flight_ended(flight_id):
                continue
            strip = strip_for(ops, flight_id)
            current.add(strip.callsign)
            self._publish(bus, topics.FLIGHT_STRIPS, strip.callsign, strip)
        for topic, key in [k for k in self._last if k[0] == topics.FLIGHT_STRIPS and k[1] not in current]:
            bus.dispose(topic, self._last.pop((topic, key)))
            self.disposed += 1

    def publish_aerodromes(self, bus) -> None:
        """
        The bases' runways and winds (phase 0-4d), whether or not anyone
        reads yet: a handful of instances that rarely change, kept for a
        console that joins later (topics.LATCHED, TRANSIENT_LOCAL).
        """
        if bus is None:
            return
        for base_id in self.ops.runways:
            self._publish(bus, topics.AERODROMES, base_id, aerodrome_state(self.ops, base_id))

    def publish_ended(self, bus) -> None:
        """
        The flights that ended (FlightEnded, phase 0-4d3), whether or not anyone reads yet:
        a strip ends with its flight, so a console that joins later tells an ended sortie from
        one that has not started only by this (topics.LATCHED, TRANSIENT_LOCAL). A flight that
        starts again (its callsign activated anew) is no longer ended.
        """
        ops = self.ops
        ended = {ops.callsign_for(aircraft_id) for aircraft_id in ops.ended_flights
                 if aircraft_id is not None and ops.knows_callsign(aircraft_id)}
        for callsign in sorted(ended):
            if (topics.FLIGHT_ENDED, callsign) not in self._last:
                self._publish(bus, topics.FLIGHT_ENDED, callsign, v1.FlightEnded(callsign, float(ops.now)))
        for key in [k for k in self._last if k[0] == topics.FLIGHT_ENDED and k[1] not in ended]:
            bus.dispose(topics.FLIGHT_ENDED, self._last.pop(key))

    def withdraw(self, bus, keep: tuple = ()) -> None:
        """Dispose every published instance (the session ends), or all but the topics in `keep` (nobody reads; a reset's first step)."""
        if bus is not None:
            for (topic, _), message in self._last.items():
                if topic in keep:
                    continue
                bus.dispose(topic, message)
                if topic == topics.FLIGHT_STRIPS:
                    self.disposed += 1
        self._last = {k: m for k, m in self._last.items() if k[0] in keep}

    def _publish(self, bus, topic: str, key: str, message) -> None:
        if self._last.get((topic, key)) == message:
            return
        self._last[(topic, key)] = message
        bus.publish(topic, message)
        self.published += 1
