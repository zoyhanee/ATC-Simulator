"""
STCA - short-term conflict alert of the operational core (phase 0-2
slice D, docs/architecture/21_phase0_engine_split.md).

* `ConflictPredictor`: linear extrapolation of two tracks over a
  look-ahead window; the vertical profile stops at the cleared level.
* `dead_reckon`: a track's last radar state carried forward over its age.
* `StcaMonitor`: the alert life cycle - raised when predicted, held for
  `hold_s` after the last prediction, dropped when the pair is excluded
  or a track is gone - and the `StcaAlert` messages (one keyed instance
  per pair, disposed when the alert ends).

Inputs are tracks: objects with `id`, `state` (location, heading,
ground_speed, vertical_speed, target_altitude) and `flight_rules`. Loss
of separation itself (the training outcome on the ground truth) is not
here: sim/evaluation.py.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from uuid import UUID

from bus import topics, v1
from core.separation import get_separation_standard
from knowledge.aircraft import Aircraft
from knowledge.flight_rules import FlightRules
from knowledge.geodesy import AzimuthalEquidistantProjection, destination
from knowledge.location import Location


@dataclass(frozen=True, slots=True)
class PredictedConflict:
    first_aircraft_id: UUID
    second_aircraft_id: UUID
    time_to_los_s: float
    cpa_distance_nm: float
    vertical_at_cpa_ft: float
    current_distance_nm: float


def _altitude_at(aircraft: Aircraft, t: float) -> float:
    state = aircraft.state
    altitude = state.location.altitude
    vs = state.vertical_speed
    target = state.target_altitude
    predicted = altitude + vs * t / 60.0
    if target is not None and vs != 0.0:
        if vs > 0:
            predicted = min(predicted, target)
        else:
            predicted = max(predicted, target)
    return predicted


def _velocity(aircraft: Aircraft) -> tuple[float, float]:
    speed = aircraft.state.ground_speed / 3600.0
    heading = math.radians(aircraft.state.heading)
    return (speed * math.sin(heading), speed * math.cos(heading))


class ConflictPredictor:
    def __init__(
        self,
        lookahead_s: float = 120.0,
        sample_step_s: float = 5.0,
    ) -> None:
        self.lookahead_s = lookahead_s
        self.sample_step_s = sample_step_s

    def predict_pair(
        self,
        first: Aircraft,
        second: Aircraft,
    ) -> PredictedConflict | None:
        a = first.state.location
        b = second.state.location
        center = Location(
            latitude=(a.latitude + b.latitude) / 2.0,
            longitude=(a.longitude + b.longitude) / 2.0,
        )
        projection = AzimuthalEquidistantProjection(center)
        ax, ay = projection.to_xy(a.latitude, a.longitude)
        bx, by = projection.to_xy(b.latitude, b.longitude)
        avx, avy = _velocity(first)
        bvx, bvy = _velocity(second)

        rx, ry = bx - ax, by - ay
        vx, vy = bvx - avx, bvy - avy
        current = math.hypot(rx, ry)
        # A track without a heading / speed estimate yet (new radar track) is
        # checked against the current separation only: no look-ahead.
        known = getattr(first, "velocity_known", True) and getattr(second, "velocity_known", True)
        lookahead = self.lookahead_s if known else 0.0

        # Quick reject: cannot close within the look-ahead window.
        closing_limit = math.hypot(vx, vy) * lookahead
        standard = get_separation_standard(
            first.flight_rules,
            second.flight_rules,
            first_altitude_ft=a.altitude,
            second_altitude_ft=b.altitude,
        )
        if current - closing_limit > standard.horizontal_nm:
            return None

        t = 0.0
        while t <= lookahead:
            dx = rx + vx * t
            dy = ry + vy * t
            horizontal = math.hypot(dx, dy)
            vertical = abs(_altitude_at(first, t) - _altitude_at(second, t))
            if horizontal < standard.horizontal_nm and vertical < standard.vertical_ft:
                # Refine closest point of approach within window.
                v2 = vx * vx + vy * vy
                t_cpa = 0.0 if v2 == 0 else max(
                    0.0, min(lookahead, -(rx * vx + ry * vy) / v2)
                )
                cpa = math.hypot(rx + vx * t_cpa, ry + vy * t_cpa)
                return PredictedConflict(
                    first_aircraft_id=first.id,
                    second_aircraft_id=second.id,
                    time_to_los_s=t if t > 0 else 0.0,
                    cpa_distance_nm=cpa,
                    vertical_at_cpa_ft=vertical,
                    current_distance_nm=current,
                )
            t += self.sample_step_s

        return None

    def predict(
        self,
        aircraft: list[Aircraft],
        exclude: set[frozenset[UUID]] | None = None,
    ) -> list[PredictedConflict]:
        exclude = exclude or set()
        results: list[PredictedConflict] = []
        for index, first in enumerate(aircraft):
            for second in aircraft[index + 1:]:
                if frozenset((first.id, second.id)) in exclude:
                    continue
                result = self.predict_pair(first, second)
                if result is not None:
                    results.append(result)
        return results


@dataclass(frozen=True, slots=True)
class StcaTrack:
    """A track as the STCA sees it (duck-types Aircraft for prediction)."""

    id: UUID
    state: object
    flight_rules: FlightRules = FlightRules.IFR
    velocity_known: bool = True     # False: current separation only, no look-ahead


def dead_reckon(state, age_s: float):
    """
    A track's last state carried forward over `age_s` (heading / ground
    speed / vertical rate, stopping at the cleared level).
    """

    if age_s <= 0.0:
        return state
    loc = state.location
    moved = destination(Location(loc.latitude, loc.longitude), state.heading,
                        state.ground_speed * age_s / 3600.0)
    altitude = loc.altitude + state.vertical_speed * age_s / 60.0
    target = state.target_altitude
    if target is not None and state.vertical_speed > 0:
        altitude = min(altitude, max(target, loc.altitude))
    elif target is not None and state.vertical_speed < 0:
        altitude = max(altitude, min(target, loc.altitude))
    return replace(state, location=Location(moved.latitude, moved.longitude, altitude))


@dataclass(slots=True)
class StcaAlertState:
    prediction: PredictedConflict
    last_seen: float        # last cycle the pair was predicted
    first_seen: float       # cycle the alert was raised


class StcaMonitor:
    """
    Alert life cycle. An alert is raised when a pair is predicted, held
    `hold_s` after its last prediction (hysteresis against radar noise)
    and dropped when the pair is excluded or one of its tracks is gone.
    """

    def __init__(self) -> None:
        self.alerts: dict[frozenset, StcaAlertState] = {}
        self.announced: set[frozenset] = set()
        self._published: dict[str, v1.StcaAlert] = {}

    def update(
        self,
        now: float,
        predictions: list[PredictedConflict],
        excluded: set[frozenset],
        present: set,
        hold_s: float,
    ) -> list[frozenset]:
        """Apply this cycle's predictions; returns the pairs raised this cycle, in alert order."""
        for prediction in predictions:
            pair = frozenset((prediction.first_aircraft_id, prediction.second_aircraft_id))
            previous = self.alerts.get(pair)
            self.alerts[pair] = StcaAlertState(prediction, now, previous.first_seen if previous else now)
        self.alerts = {
            pair: alert
            for pair, alert in self.alerts.items()
            if now - alert.last_seen <= hold_s + 1e-9 and pair not in excluded and pair <= present
        }
        raised = [pair for pair in self.alerts if pair not in self.announced]
        self.announced = set(self.alerts)
        return raised

    def predictions(self) -> list[PredictedConflict]:
        return [alert.prediction for alert in self.alerts.values()]

    def publish(self, bus, now: float, names) -> None:
        """
        One `StcaAlert` per alerted pair, published when it changed and
        disposed when the alert ends. `names(pair)` gives the pair's two
        callsigns, sorted.
        """

        if bus is None:
            return
        current: dict[str, v1.StcaAlert] = {}
        for pair, alert in self.alerts.items():
            first, second = names(pair)
            prediction = alert.prediction
            message = v1.StcaAlert(
                pair_id=f"{first}|{second}",
                first=first,
                second=second,
                first_track=0,      # system track numbers come with 0-3
                second_track=0,
                time_to_los_s=prediction.time_to_los_s,
                cpa_distance_nm=prediction.cpa_distance_nm,
                vertical_at_cpa_ft=prediction.vertical_at_cpa_ft,
                current_distance_nm=prediction.current_distance_nm,
                first_alert_s=alert.first_seen,
                held=alert.last_seen < now,
            )
            current[message.pair_id] = message
        for pair_id, message in current.items():
            if self._published.get(pair_id) != message:
                bus.publish(topics.STCA, message)
        for pair_id, message in self._published.items():
            if pair_id not in current:
                bus.dispose(topics.STCA, message)
        self._published = current

    def withdraw(self, bus) -> None:
        """Dispose every published alert (session reset: no alert outlives its session)."""
        if bus is not None:
            for message in self._published.values():
                bus.dispose(topics.STCA, message)
        self._published = {}

    def reset(self) -> None:
        self.alerts = {}
        self.announced = set()
        self._published = {}
