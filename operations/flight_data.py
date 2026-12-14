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
* `FlightDataPublisher` publishes the strips and the board on the
  engine bus at the end of every tick, a message only when its content
  changed (keyed topics, like DDS instances).

Fields the core does not hold yet - nav mode, cleared values, fuel - are
copied from the aircraft (truth bridge T15, docs/architecture/21
section 5): the core's own flight data takes them over in 0-3.
"""

from __future__ import annotations

from bus import topics, v1
from knowledge.aircraft_category import AircraftCategory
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
TURN = {None: v1.TurnDirection.TURN_SHORTEST, "L": v1.TurnDirection.TURN_LEFT, "R": v1.TurnDirection.TURN_RIGHT}


def _cleared(ops, aircraft) -> v1.ClearedValues:
    # the core's flight data (phase 0-3b); a flight without it (live ADS-B): the aircraft's targets (T14)
    record = ops.flight_store.get(aircraft.id)
    if record is not None:
        return record.cleared_values()
    state = aircraft.state
    return v1.ClearedValues(
        heading_deg=state.target_heading,
        turn_direction=TURN.get(state.turn_direction, v1.TurnDirection.TURN_SHORTEST),
        altitude_ft=state.target_altitude,
        speed_kt=state.target_speed,
        mach=state.target_mach,
        vertical_speed_fpm=None,
        cruise_speed=bool(state.cruise_speed),
        direct_to="",
        holding_fix=aircraft.holding.fix_id if aircraft.holding else "",
    )


def strip_for(ops, aircraft) -> v1.FlightStrip:
    """The flight strip of an aircraft the core knows (sortie, civil flight or ADS-B track)."""
    aircraft_id = aircraft.id
    sortie = ops.sortie_for(aircraft_id)
    military = sortie is not None or aircraft.category == AircraftCategory.MILITARY
    commit = ops.commits.get(aircraft_id)
    record = ops.flight_store.get(aircraft_id)
    strip = v1.FlightStrip(
        callsign=ops.callsign_for(aircraft_id),
        category=v1.Category.CAT_MILITARY if military else v1.Category.CAT_CIVIL,
        kind=KIND[sortie.kind] if sortie is not None else v1.FlightKind.KIND_CIVIL,
        aircraft_type=aircraft.aircraft_type or "",
        formation_size=aircraft.formation_size,
        base_id=sortie.base_id if sortie is not None else "",
        # a flight without a sortie has no phase (FS_SCHEDULED, not read back)
        status=STATUS[sortie.status] if sortie is not None else v1.FlightStatus.FS_SCHEDULED,
        identity=ops.identity_of(aircraft_id),
        ssr_code=None,
        track_number=None,
        owner=ops.handoff.owner(aircraft_id) or "",
        offered_to=ops.handoff.offered_to(aircraft_id),
        offered_at_s=ops.handoff.offered_at(aircraft_id),
        next_position=ops.next_position(aircraft_id) if sortie is not None else None,
        nav_mode=NAV[record.nav if record is not None else aircraft.nav_mode.value],
        cleared=_cleared(ops, aircraft),
        planned_moa=sortie.planned_moa if sortie is not None else "",
        assigned_moa=sortie.assigned_moa if sortie is not None else "",
        takeoff_time_s=sortie.takeoff_time if sortie is not None else 0.0,
        airborne_time_s=sortie.airborne_time if sortie is not None else None,
        mission_duration_s=sortie.mission_duration_s if sortie is not None else 0.0,
        eta_moa_entry_s=None,
        eta_arrival_s=None,
        destination_base=sortie.destination_base if sortie is not None else None,
        origin=aircraft.metadata.get("origin") or "",
        destination=aircraft.metadata.get("destination") or "",
        cdcm_responsible=ops.cdcm_responsible(sortie) if sortie is not None else None,
        commit_target=ops.callsign_for(commit) if commit is not None else None,
        # whole minutes: the strip changes once a minute, not every tick
        fuel_minutes=None if record is None or record.fuel_min is None else float(round(record.fuel_min)),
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
    """Publishes changed strips and MOA states once per tick (end of the tick)."""

    def __init__(self, operations):
        self.ops = operations
        self._last: dict[tuple[str, str], object] = {}
        self.published = 0

    def publish(self, world, bus) -> None:
        if bus is None:
            return
        if not (bus.has_readers(topics.FLIGHT_STRIPS) or bus.has_readers(topics.MOA_BOARD)):
            # nobody reads: skip building the messages; a reader joining later gets everything again
            self._last.clear()
            return
        ops = self.ops
        for moa_id in ops.board.moa_ids():
            self._publish(bus, topics.MOA_BOARD, moa_id, moa_state(ops, moa_id))
        for aircraft in world.aircraft():
            strip = strip_for(ops, aircraft)
            self._publish(bus, topics.FLIGHT_STRIPS, strip.callsign, strip)

    def _publish(self, bus, topic: str, key: str, message) -> None:
        if self._last.get((topic, key)) == message:
            return
        self._last[(topic, key)] = message
        bus.publish(topic, message)
        self.published += 1
