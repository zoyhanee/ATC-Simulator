"""
Short-term conflict prediction (STCA-like).

Linear extrapolation of both tracks over a look-ahead window. The
vertical profile respects the cleared level (aircraft stop climbing
or descending at their target altitude).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from uuid import UUID

from conflict.separation import get_separation_standard
from knowledge.aircraft import Aircraft
from knowledge.geodesy import AzimuthalEquidistantProjection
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

        # Quick reject: cannot close within the look-ahead window.
        closing_limit = math.hypot(vx, vy) * self.lookahead_s
        standard = get_separation_standard(
            first.flight_rules,
            second.flight_rules,
            first_altitude_ft=a.altitude,
            second_altitude_ft=b.altitude,
        )
        if current - closing_limit > standard.horizontal_nm:
            return None

        t = 0.0
        while t <= self.lookahead_s:
            dx = rx + vx * t
            dy = ry + vy * t
            horizontal = math.hypot(dx, dy)
            vertical = abs(_altitude_at(first, t) - _altitude_at(second, t))
            if horizontal < standard.horizontal_nm and vertical < standard.vertical_ft:
                # Refine closest point of approach within window.
                v2 = vx * vx + vy * vy
                t_cpa = 0.0 if v2 == 0 else max(
                    0.0, min(self.lookahead_s, -(rx * vx + ry * vy) / v2)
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
