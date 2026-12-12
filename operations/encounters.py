"""
Encounter injection: separation training traffic.

When one of the trainee's sorties is in transit (owned by the trainee
position, flying direct to its MOA entry and heading for it, able to
reach its cleared altitude well before the meeting, meeting it before
it reaches the hand-off to the MOA's weapons controller - taken as
handoff_radius_nm before the entry), a civil flight owned by ACC is put
on a course that meets it lead_s seconds later at the cleared altitude -
head-on, oblique or crossing. The meeting point allows for the sortie
accelerating to its cruise speed. Without a separation instruction the
pair loses separation; the STCA (2-minute look-ahead) alerts at once.

One encounter per sortie. The choice of geometry follows a generator
seeded with the session seed, so a replay injects the same traffic.
Callsigns ENC01, ENC02 ... mark the injected flights.
"""

from __future__ import annotations

import random

from knowledge.aircraft import Aircraft
from knowledge.geodesy import destination, distance_nm, initial_bearing_deg
from knowledge.nav_mode import NavMode
from knowledge.waypoint import Waypoint

# relative bearing of the intruder's track to the sortie's (deg)
GEOMETRIES = (180.0, 150.0, 210.0, 90.0, 270.0)


class EncounterInjector:
    def __init__(
        self,
        seed: str | int,
        lead_s: float = 90.0,
        margin_s: float = 20.0,
        handoff_radius_nm: float = 16.0,
        speed_kt: float = 450.0,
        aircraft_type: str = "A320",
    ) -> None:
        self.seed = seed
        self.lead_s = lead_s
        self.margin_s = margin_s
        self.handoff_radius_nm = handoff_radius_nm
        self.speed_kt = speed_kt
        self.aircraft_type = aircraft_type
        self.reset()

    def params(self) -> dict:
        """Recorded in the session config so that a replay injects the same traffic."""
        return {"lead_s": self.lead_s, "margin_s": self.margin_s, "handoff_radius_nm": self.handoff_radius_nm,
                "speed_kt": self.speed_kt, "aircraft_type": self.aircraft_type}

    def reset(self) -> None:
        self.rng = random.Random(f"encounters/{self.seed}")
        self.done: set[str] = set()
        self.count = 0

    def update(self, world, operations) -> None:
        from operations.operations import CivilFlight

        trainee = operations.trainee_position
        for sortie in operations.sorties.values():
            if sortie.callsign in self.done or sortie.aircraft_id is None:
                continue
            if operations.handoff.owner(sortie.aircraft_id) != trainee:
                continue
            aircraft = world.get_entity(sortie.aircraft_id)
            if not isinstance(aircraft, Aircraft) or aircraft.nav_mode is not NavMode.LNAV:
                continue
            state = aircraft.state
            level = state.target_altitude
            if level is None or state.ground_speed <= 0.0:
                continue
            moa = operations.airspace.moas.get(sortie.assigned_moa)
            if moa is None:
                continue
            along = self._along_track_nm(aircraft, level)
            margin_nm = state.ground_speed * self.margin_s / 3600.0
            if distance_nm(state.location, moa.entry.location) - self.handoff_radius_nm < along + margin_nm:
                continue                         # would meet at / after the hand-off
            bearing = initial_bearing_deg(state.location, moa.entry.location)
            if abs((state.heading - bearing + 180.0) % 360.0 - 180.0) > 10.0:
                continue                         # still turning onto the direct
            perf = aircraft.performance
            change = level - state.location.altitude
            rate = perf.climb_rate_fpm if change > 0 else perf.descent_rate_fpm
            if abs(change) / max(rate, 1.0) * 60.0 > self.lead_s - 40.0:
                continue                         # not at the level by the meeting

            meet = destination(state.location, state.heading, along)
            track = (state.heading + self.rng.choice(GEOMETRIES)) % 360.0
            start = destination(meet, (track + 180.0) % 360.0, self.speed_kt * self.lead_s / 3600.0)
            end = destination(meet, track, 60.0)
            self.count += 1
            callsign = f"ENC{self.count:02d}"
            operations.civil_flights.append(CivilFlight(
                callsign=callsign,
                aircraft_type=self.aircraft_type,
                spawn_time=operations.now,
                route=[Waypoint(identifier=f"{callsign}-A", location=start),
                       Waypoint(identifier=f"{callsign}-M", location=meet),
                       Waypoint(identifier=f"{callsign}-B", location=end)],
                altitude_ft=level,
                speed_kt=self.speed_kt,
                metadata={"encounter_for": sortie.callsign},
            ))
            self.done.add(sortie.callsign)

    def _along_track_nm(self, aircraft, level: float) -> float:
        """
        Distance flown in lead_s: accelerating (performance limit) from
        the current ground speed to the speed it will hold - normal
        cruise at the cleared level, or the assigned speed.
        """

        state, perf = aircraft.state, aircraft.performance
        v0 = state.ground_speed
        if state.cruise_speed:
            v1 = perf.cruise_speed_at(level)
        else:
            v1 = state.target_speed if state.target_speed is not None else v0
        accel = max(perf.acceleration_kt_s, 1e-6)
        t_acc = min(self.lead_s, abs(v1 - v0) / accel)
        v_end = v0 + (accel if v1 > v0 else -accel) * t_acc
        return ((v0 + v_end) / 2.0 * t_acc + v_end * (self.lead_s - t_acc)) / 3600.0
