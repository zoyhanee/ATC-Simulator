"""
Traffic sources.

AdsbLolProvider    : live ADS-B from https://api.adsb.lol (ODbL data,
                     free, no key at the time of writing)
JsonlReplayProvider: snapshots recorded in a console session log
                     (deterministic replay / tests)
CollectorReplayProvider: snapshots of a tools.collect_adsb file
open_replay_provider: either, by the file's first line; start_s skips
                     the first part of the recording (other traffic for
                     another headless run)
"""

from __future__ import annotations

import json
import ssl
import time
import urllib.request
from dataclasses import replace
from typing import Iterable, Protocol

from traffic.reports import TrafficSnapshot, parse_adsb_v2

ADSB_LOL_URL = "https://api.adsb.lol"
# A server timestamp further from the local clock than this is taken as
# clock skew, not data age, and ignored.
MAX_SERVER_LAG_S = 30.0
ATTRIBUTION = "ADS-B data: adsb.lol (ODbL 1.0)"

# Query circles (lat, lon, radius NM <= 250) covering the KADIZ.
KADIZ_QUERY_CIRCLES = [
    (36.3, 127.8, 250.0),
    (32.3, 126.3, 200.0),
]


def _ssl_context() -> ssl.SSLContext:
    """
    Default trust store; falls back to certifi when available (the
    python.org macOS build ships without system certificates).
    """

    context = ssl.create_default_context()
    try:
        import certifi  # type: ignore

        context.load_verify_locations(certifi.where())
    except Exception:  # noqa: BLE001 - optional dependency
        pass
    return context


class TrafficProvider(Protocol):
    name: str

    def fetch(self) -> TrafficSnapshot:
        ...


class AdsbLolProvider:
    """
    Polls the adsb.lol v2 API (/v2/lat/{lat}/lon/{lon}/dist/{nm}) for
    each query circle and merges the results (deduplicated by hex).
    """

    name = "adsb.lol"

    def __init__(
        self,
        circles: Iterable[tuple[float, float, float]] = KADIZ_QUERY_CIRCLES,
        base_url: str = ADSB_LOL_URL,
        timeout_s: float = 8.0,
        user_agent: str = "ATC-Simulator training console",
    ) -> None:
        self.circles = list(circles)
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self.user_agent = user_agent
        self._ssl = _ssl_context()

    def _get(self, url: str) -> dict:
        request = urllib.request.Request(
            url,
            headers={"User-Agent": self.user_agent, "Accept": "application/json"},
        )
        context = self._ssl if url.startswith("https") else None
        with urllib.request.urlopen(request, timeout=self.timeout_s, context=context) as response:
            return json.loads(response.read().decode("utf-8"))

    def fetch(self) -> TrafficSnapshot:
        """
        Report ages (seen_pos) count from the server's `now`, which can be
        seconds older than the download (cached responses, one request per
        circle); the age is re-based on the local time of the snapshot so
        that fetched_at - age_s is when the position was valid.
        """

        responses = []
        for lat, lon, radius in self.circles:
            url = f"{self.base_url}/v2/lat/{lat:.4f}/lon/{lon:.4f}/dist/{min(radius, 250.0):.0f}"
            payload = self._get(url)
            responses.append((payload.get("now"), parse_adsb_v2(payload)))
        fetched_at = time.time()
        merged = {}
        lags = []
        for server_now, reports in responses:
            lag = 0.0
            if isinstance(server_now, (int, float)):
                lag = fetched_at - server_now / 1000.0
                lag = lag if 0.0 <= lag <= MAX_SERVER_LAG_S else 0.0
            lags.append(lag)
            for report in reports:
                if lag:
                    report = replace(report, age_s=report.age_s + lag)
                current = merged.get(report.hex)
                if current is None or report.age_s < current.age_s:
                    merged[report.hex] = report
        return TrafficSnapshot(
            source=self.name,
            fetched_at=fetched_at,
            reports=list(merged.values()),
            server_lag_s=round(max(lags), 3) if lags else None,
        )


class JsonlReplayProvider:
    """
    Replays LIVE_TRAFFIC_SNAPSHOT events recorded in a session JSONL.
    Snapshots are returned in order; `due(sim_time)` tells whether the
    next one should be applied. start_s: the recording from that sim
    time on is replayed from sim time 0.
    """

    name = "replay"

    def __init__(self, path: str, start_s: float = 0.0) -> None:
        from traffic.reports import TrafficReport

        self.snapshots: list[TrafficSnapshot] = []
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                record = json.loads(line)
                if record.get("type") != "event" or record.get("kind") != "LIVE_TRAFFIC_SNAPSHOT":
                    continue
                data = record["data"]
                self.snapshots.append(
                    TrafficSnapshot(
                        source=f"replay:{data.get('provider')}",
                        fetched_at=data.get("fetched_at", 0.0),
                        reports=[TrafficReport.from_row(row) for row in data["aircraft"]],
                        sim_time=record["time"] - start_s,
                        applied_delay_s=data.get("delay_s", 0.0),
                    )
                )
        if start_s:
            self.snapshots = [s for s in self.snapshots if s.sim_time >= -1e-9]
        self._index = 0

    def due(self, sim_time: float) -> bool:
        return (
            self._index < len(self.snapshots)
            and self.snapshots[self._index].sim_time <= sim_time + 1e-9
        )

    def fetch(self) -> TrafficSnapshot:
        snapshot = self.snapshots[self._index]
        self._index += 1
        return snapshot

    def reset(self) -> None:
        self._index = 0


class CollectorReplayProvider(JsonlReplayProvider):
    """
    Replays the snapshots of a tools.collect_adsb file: the snapshot
    downloaded start_s seconds after the first one is applied at sim
    time 0, the next ones as far apart as they were downloaded.
    """

    name = "collector"

    def __init__(self, path: str, start_s: float = 0.0) -> None:
        from traffic.reports import TrafficReport

        self.snapshots = []
        first = None
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                record = json.loads(line)
                if record.get("type") != "snapshot":
                    continue
                fetched = record.get("fetched_at", 0.0)
                first = fetched if first is None else first
                sim_time = fetched - first - start_s
                if sim_time < -1e-9:
                    continue
                self.snapshots.append(
                    TrafficSnapshot(
                        source=f"replay:{record.get('provider')}",
                        fetched_at=fetched,
                        reports=[TrafficReport.from_row(row) for row in record.get("aircraft") or []],
                        sim_time=round(sim_time, 3),
                        server_lag_s=record.get("server_lag_s"),
                    )
                )
        self._index = 0


def open_replay_provider(path: str, start_s: float = 0.0) -> JsonlReplayProvider:
    """Replay provider for a session log or a collector file."""
    with open(path, encoding="utf-8") as handle:
        first = json.loads(handle.readline() or "{}")
    if str(first.get("schema", "")).startswith("adsb-raw/"):
        return CollectorReplayProvider(path, start_s)
    return JsonlReplayProvider(path, start_s)
