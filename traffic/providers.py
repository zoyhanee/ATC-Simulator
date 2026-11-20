"""
Traffic sources.

AdsbLolProvider    : live ADS-B from https://api.adsb.lol (ODbL data,
                     free, no key at the time of writing)
JsonlReplayProvider: snapshots recorded in a console session log
                     (deterministic replay / tests)
"""

from __future__ import annotations

import json
import ssl
import time
import urllib.request
from typing import Iterable, Protocol

from traffic.reports import TrafficSnapshot, parse_adsb_v2

ADSB_LOL_URL = "https://api.adsb.lol"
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
        merged = {}
        for lat, lon, radius in self.circles:
            url = f"{self.base_url}/v2/lat/{lat:.4f}/lon/{lon:.4f}/dist/{min(radius, 250.0):.0f}"
            for report in parse_adsb_v2(self._get(url)):
                current = merged.get(report.hex)
                if current is None or report.age_s < current.age_s:
                    merged[report.hex] = report
        return TrafficSnapshot(
            source=self.name,
            fetched_at=time.time(),
            reports=list(merged.values()),
        )


class JsonlReplayProvider:
    """
    Replays LIVE_TRAFFIC_SNAPSHOT events recorded in a session JSONL.
    Snapshots are returned in order; `due(sim_time)` tells whether the
    next one should be applied.
    """

    name = "replay"

    def __init__(self, path: str) -> None:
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
                        sim_time=record["time"],
                        applied_delay_s=data.get("delay_s", 0.0),
                    )
                )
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
