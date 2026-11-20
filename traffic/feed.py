"""
Traffic feeds: how snapshots reach the simulation.

ThreadedFeed : polls a live provider in a background thread so the
               console never blocks on the network.
ScheduledFeed: synchronous; polls on simulation time (replay, tests,
               headless runs).
"""

from __future__ import annotations

import threading
import time

from traffic.reports import TrafficSnapshot


class FeedStatus:
    __slots__ = ("ok", "message", "last_fetch", "count", "polls", "errors")

    def __init__(self) -> None:
        self.ok = False
        self.message = "starting"
        self.last_fetch: float | None = None
        self.count = 0
        self.polls = 0
        self.errors = 0


class ThreadedFeed:
    live = True

    def __init__(self, provider, interval_s: float = 10.0) -> None:
        self.provider = provider
        self.interval_s = max(2.0, interval_s)
        self.status = FeedStatus()
        self._latest: TrafficSnapshot | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="traffic-feed", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set():
            started = time.time()
            try:
                snapshot = self.provider.fetch()
                with self._lock:
                    self._latest = snapshot
                self.status.ok = True
                self.status.message = f"{len(snapshot.reports)} aircraft"
                self.status.last_fetch = snapshot.fetched_at
                self.status.count = len(snapshot.reports)
            except Exception as exc:  # noqa: BLE001 - shown in the console
                self.status.ok = False
                self.status.errors += 1
                self.status.message = f"{type(exc).__name__}: {exc}"[:80]
            self.status.polls += 1
            self._stop.wait(max(0.5, self.interval_s - (time.time() - started)))

    def poll(self, sim_time: float) -> TrafficSnapshot | None:
        """
        Return the newest snapshot not handed out yet (or None).
        """

        with self._lock:
            snapshot, self._latest = self._latest, None
        return snapshot

    def reset(self) -> None:
        with self._lock:
            self._latest = None


class ScheduledFeed:
    """
    Synchronous feed. For a replay provider (with `due`) snapshots are
    applied at their recorded simulation time; otherwise the provider
    is polled every `interval_s` of simulation time.
    """

    live = False

    def __init__(self, provider, interval_s: float = 10.0) -> None:
        self.provider = provider
        self.interval_s = interval_s
        self.status = FeedStatus()
        self._next = 0.0

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def reset(self) -> None:
        self._next = 0.0
        reset = getattr(self.provider, "reset", None)
        if callable(reset):
            reset()

    def poll(self, sim_time: float) -> TrafficSnapshot | None:
        due = getattr(self.provider, "due", None)
        if callable(due):
            if not due(sim_time):
                return None
        elif sim_time + 1e-9 < self._next:
            return None
        else:
            self._next = sim_time + self.interval_s
        try:
            snapshot = self.provider.fetch()
        except Exception as exc:  # noqa: BLE001
            self.status.ok = False
            self.status.errors += 1
            self.status.message = f"{type(exc).__name__}: {exc}"[:80]
            return None
        self.status.ok = True
        self.status.count = len(snapshot.reports)
        self.status.last_fetch = snapshot.fetched_at
        self.status.message = f"{len(snapshot.reports)} aircraft"
        return snapshot
