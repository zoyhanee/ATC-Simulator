"""
Origin / destination of civil flights from the adsb.lol route
database (POST /api/0/routeset). Routes are estimates ("plausible"
flag) derived from callsigns; multi-stop routes are reduced to the
leg the aircraft is currently flying.
"""

from __future__ import annotations

import json
import ssl
import threading
import time
import urllib.request
from dataclasses import dataclass

from knowledge.geodesy import distance_nm
from knowledge.location import Location
from traffic.providers import ADSB_LOL_URL, _ssl_context


@dataclass(frozen=True, slots=True)
class RouteInfo:
    origin: str | None
    destination: str | None
    plausible: bool
    airports: tuple[str, ...] = ()


def current_leg(airports: list[dict], latitude: float, longitude: float) -> tuple[str | None, str | None]:
    """
    Pick (origin, destination) ICAO codes of the leg on which the
    aircraft is: the leg with the smallest detour through the
    aircraft position.
    """

    if not airports:
        return (None, None)
    if len(airports) == 1:
        return (airports[0].get("icao"), None)
    here = Location(latitude, longitude)
    best = None
    best_detour = float("inf")
    for a, b in zip(airports, airports[1:]):
        pa = Location(a.get("lat", 0.0), a.get("lon", 0.0))
        pb = Location(b.get("lat", 0.0), b.get("lon", 0.0))
        detour = distance_nm(pa, here) + distance_nm(here, pb) - distance_nm(pa, pb)
        if detour < best_detour:
            best, best_detour = (a.get("icao"), b.get("icao")), detour
    return best


def parse_routeset(payload, positions: dict[str, tuple[float, float]]) -> dict[str, RouteInfo]:
    if isinstance(payload, str):
        payload = json.loads(payload)
    result: dict[str, RouteInfo] = {}
    for item in payload or []:
        callsign = str(item.get("callsign") or "").strip()
        if not callsign:
            continue
        airports = item.get("_airports") or []
        codes = [a.get("icao") for a in airports if a.get("icao")]
        if not airports and item.get("airport_codes"):
            codes = [c for c in str(item["airport_codes"]).split("-") if c and c != "unknown"]
            airports = [{"icao": c} for c in codes]
        lat, lon = positions.get(callsign, (None, None))
        if lat is not None and len(airports) > 2 and all("lat" in a for a in airports):
            origin, destination = current_leg(airports, lat, lon)
        else:
            origin = codes[0] if codes else None
            destination = codes[-1] if len(codes) > 1 else None
        result[callsign] = RouteInfo(
            origin=origin,
            destination=destination,
            plausible=bool(item.get("plausible", False)),
            airports=tuple(codes),
        )
    return result


class RouteLookup:
    """
    Background, cached route lookup. `request()` is cheap and never
    blocks; results appear in `get()` once the worker has fetched
    them (batch of up to `batch_size` callsigns every `interval_s`).
    """

    def __init__(
        self,
        base_url: str = ADSB_LOL_URL,
        interval_s: float = 15.0,
        batch_size: int = 100,
        timeout_s: float = 10.0,
        retry_after_s: float = 600.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.interval_s = interval_s
        self.batch_size = batch_size
        self.timeout_s = timeout_s
        self.retry_after_s = retry_after_s
        self._cache: dict[str, RouteInfo] = {}
        self._pending: dict[str, tuple[float, float]] = {}
        self._asked: dict[str, float] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._ssl: ssl.SSLContext = _ssl_context()
        self.last_error: str | None = None

    # ------------------------------------------------------------------

    def request(self, callsign: str, latitude: float, longitude: float) -> None:
        callsign = callsign.strip()
        if not callsign or callsign.startswith("@"):
            return
        with self._lock:
            if callsign in self._cache:
                return
            asked = self._asked.get(callsign)
            if asked is not None and time.time() - asked < self.retry_after_s:
                return
            self._pending[callsign] = (latitude, longitude)

    def get(self, callsign: str) -> RouteInfo | None:
        with self._lock:
            return self._cache.get(callsign.strip())

    # ------------------------------------------------------------------

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="route-lookup", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set():
            self.fetch_pending()
            self._stop.wait(self.interval_s)

    def fetch_pending(self) -> int:
        with self._lock:
            batch = dict(list(self._pending.items())[: self.batch_size])
            for callsign in batch:
                self._pending.pop(callsign, None)
                self._asked[callsign] = time.time()
        if not batch:
            return 0
        body = json.dumps({
            "planes": [
                {"callsign": c, "lat": lat, "lng": lon} for c, (lat, lon) in batch.items()
            ]
        }).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}/api/0/routeset",
            data=body,
            method="POST",
            headers={"Content-Type": "application/json", "User-Agent": "ATC-Simulator training console"},
        )
        try:
            context = self._ssl if self.base_url.startswith("https") else None
            with urllib.request.urlopen(request, timeout=self.timeout_s, context=context) as response:
                payload = json.loads(response.read().decode("utf-8"))
            routes = parse_routeset(payload, batch)
            self.last_error = None
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"{type(exc).__name__}: {exc}"[:80]
            return 0
        with self._lock:
            self._cache.update(routes)
        return len(routes)
