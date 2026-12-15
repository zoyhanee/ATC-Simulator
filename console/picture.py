"""
The console's picture of the air situation, built only from the core's
bus messages (phase 0-4, docs/architecture/21_phase0_engine_split.md
section 14).

The WAO console (pygame screen) is to run as a process of its own that
reads the core's messages and sends its inputs as ControlInput. This
module is the reading half: `ConsolePicture` subscribes to the session,
the radar sites, the time, the day plan, the system tracks, the flight
strips, the MOA board, the bases' runways and winds (0-4d), the STCA
alerts and the events, and keeps the latest state of each. It imports nothing of the simulator or the core (only `bus`), so
what it shows is what the contract carries.

Keys are the contract's: a track by its system track number, a strip by
its callsign, an alert by its pair. A track's flight is its correlated
callsign ("" for an uncorrelated track); `track_of(callsign)` finds it.

A SessionInfo starts a session: the picture drops the tracks, strips,
board, alerts and events of the session before (a reset publishes it
again). Radar sites, the day plan and the bases' runways are kept until
withdrawn (disposed) or replaced: they are published once per session. Session, radar sites and day plan reach a console started later
too (TRANSIENT_LOCAL on DDS, `topics.LATCHED` in process).

Kept from the messages: the flights that ended (`ended`, FlightEnded, 0-4d3: no longer
managed, e.g. landed; kept like the day plan until withdrawn), and the start of each
MOA occupant's reported extension (`moa_delays`, from the core's
MOA_DELAY_REPORTED events: the planned release before the first delay).
"""

from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass

from bus import Disposed, topics, v1


def sent_ns(message) -> int | None:
    """
    When a DDS sample was written (its source timestamp, ns); None on the in-process bus.
    All of a session's writers live in the simulator's process, so their times compare.
    """

    info = getattr(message, "sample_info", None)
    return info.source_timestamp if info is not None else None

MAX_BATCHES = 256               # track batches kept for take_batches (a console that does not take them)


@dataclass(frozen=True, slots=True)
class ConsoleTrack:
    """One system track as the console shows it (SystemTrackBatch row)."""

    track_number: int
    callsign: str                 # correlated flight, "" when uncorrelated
    mode3a: int                   # Mode 3/A code (0: none)
    mode_s: int                   # Mode S address
    latitude: float
    longitude: float
    altitude_ft: float
    heading_deg: float
    ground_speed_kt: float
    vertical_speed_fpm: float
    velocity_known: bool          # heading / speed estimated (otherwise 0 kt means "not yet known")
    source: int                   # v1.TrackSource
    plot_age_s: float
    sigma_nm: float
    sac: int                      # site of the last plot
    sic: int
    coast_s: float


def tracks_of(batch: v1.SystemTrackBatch) -> list[ConsoleTrack]:
    """The rows of a SystemTrackBatch (an older writer without velocity_known: all known)."""

    known = list(batch.velocity_known or [])
    known += [True] * (len(batch.track_number) - len(known))
    return [
        ConsoleTrack(
            track_number=batch.track_number[i], callsign=batch.callsign[i], mode3a=batch.mode3a[i],
            mode_s=batch.mode_s[i], latitude=batch.lat_deg[i], longitude=batch.lon_deg[i],
            altitude_ft=batch.altitude_ft[i], heading_deg=batch.heading_deg[i],
            ground_speed_kt=batch.ground_speed_kt[i], vertical_speed_fpm=batch.vertical_speed_fpm[i],
            velocity_known=bool(known[i]), source=batch.source[i], plot_age_s=batch.plot_age_s[i],
            sigma_nm=batch.sigma_nm[i], sac=batch.last_sac[i], sic=batch.last_sic[i], coast_s=batch.coast_s[i],
        )
        for i in range(len(batch.track_number))
    ]


class ConsolePicture:
    """The latest core messages a console draws from; `update()` reads what arrived."""

    def __init__(self, bus, event_limit: int = 500) -> None:
        self._session = bus.reader(topics.SESSION)
        self._sensors = bus.reader(topics.SENSOR_STATUS)
        self._plans = bus.reader(topics.DAY_PLAN)
        self._time = bus.reader(topics.TIME)
        self._tracks = bus.reader(topics.SYSTEM_TRACKS)
        self._strips = bus.reader(topics.FLIGHT_STRIPS)
        self._ended = bus.reader(topics.FLIGHT_ENDED)
        self._moas = bus.reader(topics.MOA_BOARD)
        self._aerodromes = bus.reader(topics.AERODROMES)
        self._alerts = bus.reader(topics.STCA)
        self._events = bus.reader(topics.EVENTS)
        self.session: v1.SessionInfo | None = None
        # SessionInfo arrivals: a reload can publish the same session id again (SimulatorHost)
        self.sessions = 0
        self.session_ns: int | None = None      # when the session's SessionInfo was written (DDS)
        self.config: dict = {}
        self.sensors: dict[tuple[int, int], v1.SensorStatus] = {}
        # the day plan, like the radar sites, outlives a SessionInfo: it is published once per
        # session and may arrive before it on DDS; the writer withdraws (disposes) the old plan
        self.plans: dict[str, v1.PlannedFlight] = {}
        # the bases' runways (0-4d) too: every session publishes all of them again
        self.aerodromes: dict[str, v1.AerodromeState] = {}
        # the flights that ended (FlightEnded, 0-4d3): kept like the plan, withdrawn with the session
        # (a strip ends with its flight, so a console that joins later learns of the end only so)
        self.ended: set[str] = set()
        self.event_limit = event_limit
        self._clear_session()

    def _clear_session(self) -> None:
        self.tick = 0
        self.time_s = 0.0
        self.tracks: dict[int, ConsoleTrack] = {}
        self._by_callsign: dict[str, ConsoleTrack] = {}
        self.strips: dict[str, v1.FlightStrip] = {}
        # the track batches since the last take_batches (one per tick: the track history, 0-4d3)
        self._batches: list[tuple[float, list[ConsoleTrack]]] = []
        self.moa_delays: dict[str, float] = {}
        self.moas: dict[str, v1.MoaState] = {}
        self.alerts: dict[str, v1.StcaAlert] = {}
        self.events: deque[v1.Event] = deque(maxlen=self.event_limit)
        # events not yet taken by the console's event line (take_events)
        self._arrived: deque[v1.Event] = deque(maxlen=self.event_limit)

    def close(self) -> None:
        """Stop reading (a console that closes on a bus that others go on using)."""
        for reader in (self._session, self._sensors, self._plans, self._time, self._tracks, self._strips,
                       self._ended, self._moas, self._aerodromes, self._alerts, self._events):
            reader.close()

    # -- reading -------------------------------------------------------------

    def update(self) -> bool:
        """Apply everything that arrived since the last call; whether anything did."""

        changed = False
        for message in self._session.take():
            if isinstance(message, Disposed):     # an ended session (its engine closed): the next one follows
                continue
            self.session = message
            self.sessions += 1
            # on DDS the console's queues (and a late reader's history) may still hold the old
            # session's tracks, time and events: those written before this SessionInfo are dropped
            self.session_ns = sent_ns(message)
            self.config = json.loads(message.config_json or "{}")
            self._clear_session()
            changed = True
        for message in self._sensors.take():
            if isinstance(message, Disposed):
                self.sensors.pop((message.message.sac, message.message.sic), None)
            else:
                self.sensors[(message.sac, message.sic)] = message
            changed = True
        changed |= self._keyed(self._plans, self.plans, lambda m: m.callsign)
        strips = self._strips.take()
        for message in strips:
            if isinstance(message, Disposed):
                self.strips.pop(message.message.callsign, None)
            else:
                self.strips[message.callsign] = message
        changed |= bool(strips)
        for message in self._ended.take():
            if isinstance(message, Disposed):
                self.ended.discard(message.message.callsign)
            else:
                self.ended.add(message.callsign)
            changed = True
        changed |= self._keyed(self._moas, self.moas, lambda m: m.moa_id)
        changed |= self._keyed(self._alerts, self.alerts, lambda m: m.pair_id)
        changed |= self._keyed(self._aerodromes, self.aerodromes, lambda m: m.base_id)
        batches = self._current(self._tracks.take())
        if batches:
            # each batch holds every system track of its tick; a console in another process may get
            # several at once, all kept for the track history (take_batches)
            rows = [tracks_of(batch) for batch in batches]
            self._batches.extend((batch.stamp.time_s, tracks) for batch, tracks in zip(batches, rows, strict=True))
            del self._batches[:-MAX_BATCHES]
            self.tracks = {track.track_number: track for track in rows[-1]}
            # the time of the tracks: a console that joins later (TimeSync is not kept) has it at once
            self._advance(batches[-1].stamp)
            self._by_callsign = {track.callsign: track for track in self.tracks.values() if track.callsign}
            changed = True
        for message in self._current(self._time.take()):
            self._advance(message.stamp)
            changed = True
        events = self._current(self._events.take())
        self.events.extend(events)
        self._arrived.extend(events)
        for event in events:
            if event.kind == "MOA_DELAY_REPORTED":
                data = json.loads(event.data_json or "{}")
                occupant, previous = data.get("occupant"), data.get("previous_release_time")
                if occupant and isinstance(previous, (int, float)):
                    self.moa_delays.setdefault(occupant, float(previous))
        return changed or bool(events)

    def _current(self, messages: list) -> list:
        """
        The samples of the current session (the old session's leftovers dropped, DDS only). These
        topics have no key: an instance DDS calls ended (its writer gone) carries nothing new.
        """
        since = self.session_ns
        return [message for message in messages if not isinstance(message, Disposed)
                and (since is None or (sent_ns(message) or since) >= since)]

    def _advance(self, stamp: v1.Stamp) -> None:
        if stamp.tick >= self.tick:
            self.tick, self.time_s = stamp.tick, stamp.time_s

    @staticmethod
    def _keyed(reader, store: dict, key) -> bool:
        messages = reader.take()
        for message in messages:
            if isinstance(message, Disposed):
                store.pop(key(message.message), None)
            else:
                store[key(message)] = message
        return bool(messages)

    # -- lookups -------------------------------------------------------------

    @property
    def trainee_position(self) -> str | None:
        return self.session.trainee_position if self.session is not None else None

    @property
    def clock_s(self) -> float:
        """Local clock of the session (start clock + session time), seconds of the day."""
        start = self.session.start_clock_s if self.session is not None else 0.0
        return start + self.time_s

    @property
    def has_clock(self) -> bool:
        """Whether the session has a local clock (otherwise only T+; start_clock_s 0 is not midnight)."""
        return self.session is not None and bool(self.session.has_clock)

    def take_events(self) -> list[v1.Event]:
        """The events that arrived since the last call, in order (a SessionInfo drops the old session's)."""
        events = list(self._arrived)
        self._arrived.clear()
        return events

    def take_batches(self) -> list[tuple[float, list[ConsoleTrack]]]:
        """The track batches that arrived since the last call, in order: (session time, tracks)."""
        batches, self._batches = self._batches, []
        return batches

    def track_of(self, callsign: str) -> ConsoleTrack | None:
        return self._by_callsign.get(callsign)

    def strip_of(self, callsign: str) -> v1.FlightStrip | None:
        return self.strips.get(callsign)

    def plan_of(self, callsign: str) -> v1.PlannedFlight | None:
        return self.plans.get(callsign)

    def site_code(self, sac: int, sic: int) -> str | None:
        """Code of the radar site of a plot (SensorStatus), None if unknown."""
        status = self.sensors.get((sac, sic))
        return status.code if status is not None else None

    def alert_pairs(self) -> list[tuple[str, str]]:
        return [(alert.first, alert.second) for alert in self.alerts.values()]
