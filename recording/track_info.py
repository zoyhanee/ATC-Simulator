"""
Per-aircraft track information for the session record (phase 0-3e).

The session log and the dataset tools keep, for every simulated
aircraft, its data-block fields as the simulator knows them - type,
formation, nav mode, holding fix, fuel, origin / destination of the
aircraft, whether it is ADS-B traffic - together with the core's flight
data for it (owner, identity, sortie phase ...; operations.flight_data).
This is the training record, not what the core knows: the console and
the agents use Operations.track_info, which reads the core's data only.

The session record keeps the two halves apart (phase 0-6b2): the
simulator's data of each aircraft (simulated_track_info, truth part)
and the core's flight data of each track it sees and flight it holds
(core_flight_data, core part); recording.merge joins them by id.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from operations.flight_data import strip_fields, strip_for
from operations.operations import TrackInfo


def recorded_track_info(operations, aircraft) -> TrackInfo:
    """The record's track information of a simulated aircraft (its values and the core's flight data)."""
    return replace(simulated_track_info(aircraft), **strip_fields(strip_for(operations, aircraft.id)))


def core_flight_data(operations, observation) -> dict[Any, dict[str, Any]]:
    """
    The core's half (phase 0-6b2): its flight data (operations.flight_data
    strip fields) of every track it sees and every flight it holds
    (Operations.flight_ids), from its own data only. A seen track it has
    no flight for is unidentified ("U") with no owner; an aircraft it
    neither sees nor holds has no entry (recording.merge reads it as
    unidentified with no owner, as before 0-6b2, except a flight the
    core ended while the simulator still flies it: its identity now
    reads "U", not the one the core gave it).
    """
    seen = observation.aircraft_states if observation is not None else {}
    ids = dict.fromkeys([*seen, *operations.flight_ids()])
    return {flight_id: strip_fields(strip_for(operations, flight_id)) for flight_id in ids}


def simulated_track_info(aircraft) -> TrackInfo:
    """The simulator's half: what the simulated aircraft is (the core's flight-data fields left at their defaults)."""
    return TrackInfo(
        callsign=aircraft.callsign,
        category=aircraft.category.value,
        aircraft_type=aircraft.aircraft_type,
        formation_size=aircraft.formation_size,
        nav_mode=aircraft.nav_mode.value,
        holding_fix=aircraft.holding.fix_id if aircraft.holding else None,
        fuel_minutes=aircraft.state.fuel_minutes,
        origin=aircraft.metadata.get("origin"),
        destination=aircraft.metadata.get("destination"),
        track_source="ADSB" if "adsb_hex" in aircraft.metadata else "SIM",
        adsb_hex=aircraft.metadata.get("adsb_hex"),
        report_time=aircraft.metadata.get("adsb_report_time"),
        owner=None,
        offered_to=None,
        offered_at=None,
    )
