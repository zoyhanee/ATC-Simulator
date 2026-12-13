"""
STCA input from the engine's observation (phase 0-2 slice D bridge).

The STCA itself is part of the operational core (core/stca.py). Here the
engine's observation - perceived states keyed by aircraft id (truth
bridges T1/T2) - becomes STCA tracks, with the flight rules taken from
the aircraft (T16). 0-3 feeds the STCA from the core tracks instead.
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
