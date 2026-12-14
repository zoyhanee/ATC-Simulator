"""
STCA input from the engine's observation.

The STCA itself is part of the operational core (core/stca.py). Since
phase 0-3 the observation is built from the core's system tracks and
flight data, and `observed_tracks` turns it into STCA tracks with the
flight rules of the flight plans. `system_tracks` (aircraft list from
the simulation, flight rules from the aircraft: truth bridge T16) is
kept for scenarios without flight plans and for the TRUTH comparison.
"""

from __future__ import annotations

from core.stca import (  # noqa: F401 (re-exported)
    ConflictPredictor,
    PredictedConflict,
    StcaTrack,
    dead_reckon,
)
from knowledge.aircraft import Aircraft

# earlier name of the STCA track
SystemTrack = StcaTrack


def observed_tracks(observation, now: float, flight_rules_of) -> list[StcaTrack]:
    """
    STCA tracks of every flight in the observation, dead-reckoned over the
    plot age plus the time since the observation; flight rules from the
    core's flight data (`flight_rules_of(flight id)`). A track whose
    heading and speed are not yet estimated is checked against the
    current separation only (`StcaTrack.velocity_known`).
    """

    tracks = []
    quality = observation.quality or {}
    for flight_id, state in observation.aircraft_states.items():
        track_quality = quality.get(flight_id)
        age = getattr(track_quality, "age_s", 0.0) + max(0.0, now - observation.time)
        if age > 0.0:
            state = dead_reckon(state, age)
        tracks.append(StcaTrack(
            flight_id, state, flight_rules_of(flight_id), getattr(track_quality, "velocity_known", True),
        ))
    return tracks


def system_tracks(observation, aircraft: list[Aircraft], now: float) -> list[StcaTrack]:
    """
    System tracks from an observation: each perceived aircraft's last
    radar plot extrapolated over its age (heading / ground speed /
    vertical rate, stopping at the cleared level). Aircraft without a
    radar track are not seen by the STCA.
    """

    tracks = []
    states = observation.aircraft_states
    quality = observation.quality or {}
    for a in aircraft:
        state = states.get(a.id)
        if state is None:
            continue
        age = getattr(quality.get(a.id), "age_s", 0.0) + max(0.0, now - observation.time)
        if age > 0.0:
            state = dead_reckon(state, age)
        tracks.append(StcaTrack(a.id, state, a.flight_rules))
    return tracks
