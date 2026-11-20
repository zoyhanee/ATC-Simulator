"""
Check that live ADS-B traffic can be fetched from this computer.

    python -m tools.live_traffic_check
    python -m tools.live_traffic_check --all     # include military/anonymous
"""

from __future__ import annotations

import argparse
import time

from traffic.providers import ATTRIBUTION, AdsbLolProvider
from traffic.reports import is_civil


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()

    provider = AdsbLolProvider()
    started = time.time()
    try:
        snapshot = provider.fetch()
    except Exception as exc:  # noqa: BLE001
        print(f"FAILED: {type(exc).__name__}: {exc}")
        print("Check internet access to https://api.adsb.lol (proxy / firewall).")
        raise SystemExit(1)

    reports = snapshot.reports if args.all else [r for r in snapshot.reports if is_civil(r)]
    print(f"{ATTRIBUTION}")
    print(f"{len(snapshot.reports)} aircraft received, {len(reports)} shown, {time.time() - started:.1f}s")
    for r in sorted(reports, key=lambda r: -r.altitude_ft)[:25]:
        print(
            f"  {r.callsign or r.hex:9s} {r.aircraft_type or '----':5s} "
            f"{r.latitude:7.3f} {r.longitude:8.3f}  FL{r.altitude_ft / 100:03.0f}  "
            f"{r.ground_speed_kt:4.0f}kt {r.track_deg:5.1f}°  age {r.age_s:.1f}s"
            + ("  MIL" if r.military else "")
        )


if __name__ == "__main__":
    main()
