"""
Core STCA (phase 0-2 slice D): alert life cycle and StcaAlert messages.
"""

from uuid import uuid4

from bus import Disposed, InProcessBus, topics
from core.stca import ConflictPredictor, PredictedConflict, StcaMonitor, StcaTrack, dead_reckon
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location

A, B, C = uuid4(), uuid4(), uuid4()
NAMES = {A: "ALPHA", B: "BRAVO", C: "CHARLIE"}


def names(pair) -> list[str]:
    return sorted(NAMES[i] for i in pair)


def predicted(first, second, ttl=60.0, cpa=1.0) -> PredictedConflict:
    return PredictedConflict(first, second, time_to_los_s=ttl, cpa_distance_nm=cpa,
                             vertical_at_cpa_ft=0.0, current_distance_nm=12.0)


def test_alert_is_raised_once_held_then_dropped() -> None:
    stca = StcaMonitor()
    pair = frozenset((A, B))
    assert stca.update(10.0, [predicted(A, B)], set(), {A, B}, hold_s=8.0) == [pair]
    assert stca.update(11.0, [predicted(A, B, ttl=59.0)], set(), {A, B}, hold_s=8.0) == []
    assert stca.alerts[pair].first_seen == 10.0 and stca.alerts[pair].last_seen == 11.0
    assert stca.update(19.0, [], set(), {A, B}, hold_s=8.0) == []      # held: 8 s since the last prediction
    assert pair in stca.alerts
    assert stca.update(20.0, [], set(), {A, B}, hold_s=8.0) == []
    assert pair not in stca.alerts
    # raised again later: a new alert
    assert stca.update(30.0, [predicted(A, B)], set(), {A, B}, hold_s=8.0) == [pair]
    assert stca.alerts[pair].first_seen == 30.0


def test_alert_drops_when_excluded_or_a_track_is_gone() -> None:
    stca = StcaMonitor()
    stca.update(0.0, [predicted(A, B), predicted(B, C)], set(), {A, B, C}, hold_s=8.0)
    stca.update(1.0, [], {frozenset((A, B))}, {A, B, C}, hold_s=8.0)
    assert set(stca.alerts) == {frozenset((B, C))}
    stca.update(2.0, [], set(), {A, B}, hold_s=8.0)
    assert stca.alerts == {}


def test_alerts_are_keyed_messages_published_on_change_and_disposed() -> None:
    bus = InProcessBus()
    reader = bus.reader(topics.STCA)
    stca = StcaMonitor()

    stca.update(10.0, [predicted(A, B)], set(), {A, B}, hold_s=8.0)
    stca.publish(bus, 10.0, names)
    (raised,) = reader.take()
    assert raised.pair_id == "ALPHA|BRAVO" and (raised.first, raised.second) == ("ALPHA", "BRAVO")
    assert raised.time_to_los_s == 60.0 and raised.first_alert_s == 10.0 and not raised.held

    stca.publish(bus, 10.0, names)                                     # unchanged: nothing new
    assert reader.take() == []

    stca.update(11.0, [], set(), {A, B}, hold_s=8.0)
    stca.publish(bus, 11.0, names)
    (held,) = reader.take()
    assert held.pair_id == "ALPHA|BRAVO" and held.held

    stca.update(20.0, [], set(), {A, B}, hold_s=8.0)
    stca.publish(bus, 20.0, names)
    (ended,) = reader.take()
    assert isinstance(ended, Disposed) and ended.message.pair_id == "ALPHA|BRAVO"
    assert bus.disposed[topics.STCA] == 1


def test_dead_reckoning_stops_at_the_cleared_level() -> None:
    state = AircraftState(location=Location(36.0, 127.0, 10000.0), heading=90.0, ground_speed=360.0,
                          vertical_speed=3000.0, target_altitude=11000.0)
    moved = dead_reckon(state, 60.0)
    assert moved.location.altitude == 11000.0
    assert moved.location.longitude > 127.0 and abs(moved.location.latitude - 36.0) < 0.01
    assert dead_reckon(state, 0.0) is state


def test_predictor_works_on_stca_tracks() -> None:
    a = StcaTrack(A, AircraftState(location=Location(36.0, 127.0, 20000.0), heading=90.0, ground_speed=480.0))
    b = StcaTrack(B, AircraftState(location=Location(36.0, 127.2, 20000.0), heading=270.0, ground_speed=480.0))
    (conflict,) = ConflictPredictor().predict([a, b])
    assert {conflict.first_aircraft_id, conflict.second_aircraft_id} == {A, B}
    assert conflict.time_to_los_s < 120.0
