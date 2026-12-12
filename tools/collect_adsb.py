"""
Standalone ADS-B collector: polls adsb.lol over the KADIZ like the
console's live traffic, without running the simulator, and appends
the raw snapshots to one JSON-lines file per UTC day. The console only
records live traffic while a session is open; this keeps collecting.

    python -m tools.collect_adsb                         # until Ctrl+C
    python -m tools.collect_adsb --interval 10 --out-dir data/adsb
    python -m tools.collect_adsb --once                  # one poll (check)
    python -m tools.collect_adsb --duration 60           # minutes

File <out-dir>/adsb_<YYYYMMDD>.jsonl (UTC day of the download):

  {"type": "header", "schema": "adsb-raw/1", "fields": [...], ...}
  {"type": "snapshot", "provider": ..., "fetched_at": <epoch s>, "aircraft": [[...], ...]}

Rows use the LIVE_TRAFFIC_SNAPSHOT layout (traffic.reports.REPORT_FIELDS);
only civil reports are kept, as in the console. Export them with
`python -m tools.export_dataset data/adsb` (table adsb_reports).
Data: adsb.lol, ODbL 1.0 - keep the attribution with derived datasets.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from typing import Callable

from traffic.providers import ATTRIBUTION, KADIZ_QUERY_CIRCLES, AdsbLolProvider
from traffic.reports import REPORT_FIELDS, is_civil

SCHEMA = "adsb-raw/1"


class AdsbCollector:
    def __init__(self, provider, out_dir: str, civil_only: bool = True,
                 clock: Callable[[], float] = time.time) -> None:
        self.provider = provider
        self.out_dir = out_dir
        self.civil_only = civil_only
        self.clock = clock
        self.snapshots = 0
        self.reports = 0

    def path_for(self, epoch_s: float) -> str:
        day = datetime.fromtimestamp(epoch_s, tz=timezone.utc).strftime("%Y%m%d")
        return os.path.join(self.out_dir, f"adsb_{day}.jsonl")

    def _header(self) -> dict:
        return {
            "type": "header",
            "schema": SCHEMA,
            "fields": list(REPORT_FIELDS),
            "provider": getattr(self.provider, "name", None),
            "circles": [list(c) for c in getattr(self.provider, "circles", [])],
            "civil_only": self.civil_only,
            "attribution": ATTRIBUTION,
            "created_utc": datetime.now(timezone.utc).isoformat(),
        }

    def poll_once(self) -> int:
        """Fetch one snapshot and append it; returns the reports kept."""
        snapshot = self.provider.fetch()
        reports = [r for r in snapshot.reports if is_civil(r)] if self.civil_only else list(snapshot.reports)
        path = self.path_for(snapshot.fetched_at)
        os.makedirs(self.out_dir, exist_ok=True)
        new_file = not os.path.exists(path) or os.path.getsize(path) == 0
        with open(path, "a", encoding="utf-8") as handle:
            if new_file:
                handle.write(json.dumps(self._header(), ensure_ascii=False) + "\n")
            handle.write(json.dumps({
                "type": "snapshot",
                "provider": snapshot.source,
                "fetched_at": round(snapshot.fetched_at, 3),
                "server_lag_s": snapshot.server_lag_s,
                "aircraft": [r.to_row() for r in reports],
            }, ensure_ascii=False) + "\n")
        self.snapshots += 1
        self.reports += len(reports)
        return len(reports)

    def run(self, interval_s: float = 10.0, duration_s: float | None = None,
            sleep: Callable[[float], None] = time.sleep, log=print) -> None:
        start = self.clock()
        backoff = interval_s
        next_poll = start
        while duration_s is None or self.clock() - start < duration_s:
            wait = next_poll - self.clock()
            if wait > 0:
                sleep(wait)
            try:
                kept = self.poll_once()
                backoff = interval_s
                next_poll += interval_s
                if self.snapshots % 30 == 1:
                    log(f"{datetime.now().strftime('%H:%M:%S')} snapshot {self.snapshots}: {kept} aircraft "
                        f"({self.reports} reports total)")
            except Exception as exc:  # noqa: BLE001 - keep collecting
                log(f"fetch failed ({type(exc).__name__}: {exc}); retry in {backoff:.0f} s")
                next_poll = self.clock() + backoff
                backoff = min(backoff * 2, 300.0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-dir", default="data/adsb")
    parser.add_argument("--interval", type=float, default=10.0, help="seconds between polls")
    parser.add_argument("--duration", type=float, default=None, help="minutes (default: until Ctrl+C)")
    parser.add_argument("--once", action="store_true", help="poll once and exit")
    args = parser.parse_args(argv)

    collector = AdsbCollector(AdsbLolProvider(circles=KADIZ_QUERY_CIRCLES), args.out_dir)
    if args.once:
        try:
            kept = collector.poll_once()
        except Exception as exc:  # noqa: BLE001
            print(f"fetch failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        print(f"{kept} civil aircraft -> {collector.path_for(time.time())}")
        return 0
    print(f"collecting every {args.interval:.0f} s -> {args.out_dir} (Ctrl+C to stop). {ATTRIBUTION}")
    try:
        collector.run(args.interval, None if args.duration is None else args.duration * 60.0)
    except KeyboardInterrupt:
        pass
    print(f"{collector.snapshots} snapshots, {collector.reports} reports")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
