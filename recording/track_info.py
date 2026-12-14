"""
Per-aircraft track information for the session record (phase 0-3e).

The session log and the dataset tools keep, for every simulated
aircraft, its data-block fields as the simulator knows them - type,
formation, nav mode, holding fix, fuel, origin / destination of the
aircraft, whether it is ADS-B traffic - together with the core's flight
data for it (owner, identity, sortie phase ...; operations.flight_data).
This is the training record, not what the core knows: the console and
the agents use Operations.track_info, which reads the core's data only.
"""

from __future__ import annotations

from operations.flight_data import strip_fields, strip_for
from operations.operations import TrackInfo


def recorded_track_info(operations, aircraft) -> TrackInfo:
    """The record's track information of a simulated aircraft (its values and the core's flight data)."""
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
        **strip_fields(strip_for(operations, aircraft.id)),
    )
