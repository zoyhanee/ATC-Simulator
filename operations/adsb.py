"""
Live civil ADS-B traffic in the operational core (phase 0-3e,
docs/architecture/21_phase0_engine_split.md section 5, T14 and T1).

The simulator side (sim.live_traffic.LiveTrafficManager) puts the feed's
reports into the simulated world and sends each applied snapshot as an
`AdsbBatch` (ASTERIX CAT021 items plus the feed's aircraft type and
registration). The core keeps its own list of ADS-B flights from those
messages only:

* a new ICAO address is a new flight, owned by ACC, with the callsign
  of the report (the registration or the address when it has none) and
  the civil identity of the ADIZ at its reported position, extrapolated
  to now on its reported track and ground speed (at most 60 s);
* a later report with another callsign renames the flight;
* a flight without a report for max_age_s ends: its hand-off record
  goes and its radar track is dropped at once;
* the flight keeps the feed's aircraft type, the time its last report
  was valid and, when the core has a route lookup (traffic.routes, its
  own, runtime.core_engine.CoreEngine.route_lookup), its origin and
  destination - what its flight
  strip and data block show (operations.flight_data).

The flight id is derived from the ICAO address (`flight_id`), so a
flight that comes back after it ended has the same id. The radar
replies of an ADS-B aircraft carry its ICAO address as the Mode S
address, so the core identifies its radar track by the address
(`flight_of`): an uncorrelated track is observed as its ADS-B flight,
not through the simulated aircraft (T1 removed).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from bus import topics
from knowledge.geodesy import destination
from knowledge.location import Location
from operations.adiz import civil_identity_at
from traffic.reports import ADSB_SOURCE, adsb_flight_id, hex_of_address


def flight_id(hex_id: str) -> UUID:
    """Flight id of an ADS-B flight (traffic.reports.adsb_flight_id: the aircraft's id on the simulator side)."""
    return adsb_flight_id(hex_id)


@dataclass
class AdsbFlight:
    flight_id: UUID
    hex: str
    callsign: str           # the report's callsign, else the registration, else the address
    aircraft_type: str
    registration: str
    last_seen: float        # core time of the last report
    report_time: float = 0.0              # time the last report was valid
    origin: str | None = None             # route lookup (traffic.routes), when one is given
    destination: str | None = None


class AdsbFlights:
    def __init__(self, operations, max_age_s: float = 60.0, max_extrapolation_s: float = 60.0) -> None:
        self.ops = operations
        self.max_age_s = max_age_s
        self.max_extrapolation_s = max_extrapolation_s
        self.flights: dict[int, AdsbFlight] = {}          # ICAO address -> flight
        self._by_id: dict[UUID, AdsbFlight] = {}
        # traffic.routes.RouteLookup: origin / destination by callsign (the core's own lookup), optional
        self.routes = None
        self._reader = None

    def attach(self, bus) -> None:
        self._reader = bus.reader(topics.ADSB)

    def detach(self) -> None:
        """Stop reading the bus (the session ended on a bus that outlives it, phase 0-4d2)."""
        if self._reader is not None:
            self._reader.close()
            self._reader = None

    def reset(self) -> None:
        self.flights.clear()
        self._by_id.clear()
        if self._reader is not None:
            self._reader.take()

    def flight_of(self, address: int) -> UUID | None:
        """The ADS-B flight of a radar track's Mode S address (None: not an ADS-B flight)."""
        flight = self.flights.get(address)
        return flight.flight_id if flight is not None else None

    def get(self, flight_id: UUID) -> AdsbFlight | None:
        return self._by_id.get(flight_id)

    def __iter__(self):
        return iter(self.flights.values())

    # ------------------------------------------------------------------

    def update(self, world) -> None:
        """Reports received this tick, then the flights without a report for max_age_s end."""
        if self._reader is not None:
            for batch in self._reader.take():
                self._apply(world, batch)
        self._expire()

    def _apply(self, world, batch) -> None:
        ops = self.ops
        now = ops.now
        for i, address in enumerate(batch.address):
            hex_id = hex_of_address(address)
            callsign = batch.callsign[i] or batch.registration[i] or hex_id.upper()
            flight = self.flights.get(address)
            if flight is None:
                flight = self.flights[address] = AdsbFlight(
                    flight_id(hex_id), hex_id, callsign, batch.aircraft_type[i], batch.registration[i], now,
                )
                self._by_id[flight.flight_id] = flight
                ops.handoff.assign(flight.flight_id, "ACC")
                ops.register_callsign(flight.flight_id, callsign)
                location = self._position_now(batch, i, now)
                ops.set_identity(
                    world, flight.flight_id, civil_identity_at(ops.adiz_zones, location, hex_id, callsign),
                    source=ADSB_SOURCE, emit=False, auto=True,
                )
            elif flight.callsign != callsign and batch.callsign[i]:
                flight.callsign = callsign
                ops.register_callsign(flight.flight_id, callsign)
            flight.last_seen = now
            flight.report_time = batch.report_time_s[i]
            if self.routes is not None and batch.callsign[i]:
                route = self.routes.get(batch.callsign[i])
                if route is None:
                    self.routes.request(batch.callsign[i], batch.lat_deg[i], batch.lon_deg[i])
                else:
                    flight.origin, flight.destination = route.origin, route.destination

    def _position_now(self, batch, i: int, now: float) -> Location:
        """The reported position extrapolated to now on the reported track (at most max_extrapolation_s)."""
        age = min(max(now - batch.report_time_s[i], 0.0), self.max_extrapolation_s)
        position = Location(batch.lat_deg[i], batch.lon_deg[i])
        speed = batch.ground_speed_kt[i]
        if speed > 0 and age > 0:
            position = destination(position, batch.track_deg[i], speed * age / 3600.0)
        return position

    def _expire(self) -> None:
        now = self.ops.now
        for address, flight in list(self.flights.items()):
            if now - flight.last_seen <= self.max_age_s:
                continue
            del self.flights[address]
            self._by_id.pop(flight.flight_id, None)
            self.ops.handoff.remove(flight.flight_id)
