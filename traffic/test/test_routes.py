import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from traffic.routes import RouteLookup, current_leg, parse_routeset

# Real /api/0/routeset response (trimmed), adsb.lol 2026-11
RESPONSE = [
    {"callsign": "KAL327", "airport_codes": "RKSI-ZLXY-ZHCC", "plausible": True,
     "_airports": [
         {"icao": "RKSI", "lat": 37.4691, "lon": 126.451},
         {"icao": "ZLXY", "lat": 34.4471, "lon": 108.752},
         {"icao": "ZHCC", "lat": 34.5197, "lon": 113.841}]},
    {"callsign": "QTR859", "airport_codes": "RKSI-OTHH", "plausible": True,
     "_airports": [{"icao": "RKSI", "lat": 37.4691, "lon": 126.451},
                   {"icao": "OTHH", "lat": 25.273, "lon": 51.608}]},
    {"callsign": "XYZ1", "airport_codes": "unknown", "plausible": False, "_airports": []},
]


def test_two_airport_route() -> None:
    routes = parse_routeset(RESPONSE, {"QTR859": (37.58, 126.28)})
    assert routes["QTR859"].origin == "RKSI"
    assert routes["QTR859"].destination == "OTHH"
    assert routes["QTR859"].plausible


def test_multi_stop_route_uses_current_leg() -> None:
    # Over the Yellow Sea westbound: first leg RKSI -> ZLXY
    routes = parse_routeset(RESPONSE, {"KAL327": (37.0, 124.0)})
    assert (routes["KAL327"].origin, routes["KAL327"].destination) == ("RKSI", "ZLXY")
    # Between Xi'an and Zhengzhou: second leg
    assert current_leg(RESPONSE[0]["_airports"], 34.5, 111.0) == ("ZLXY", "ZHCC")


def test_unknown_route() -> None:
    routes = parse_routeset(RESPONSE, {})
    assert routes["XYZ1"].destination is None
    assert not routes["XYZ1"].plausible


class _Handler(BaseHTTPRequestHandler):
    bodies = []

    def do_POST(self):  # noqa: N802
        length = int(self.headers["Content-Length"])
        _Handler.bodies.append(json.loads(self.rfile.read(length)))
        body = json.dumps(RESPONSE).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_lookup_batches_and_caches() -> None:
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        lookup = RouteLookup(base_url=f"http://127.0.0.1:{server.server_port}")
        lookup.request("QTR859", 37.58, 126.28)
        lookup.request("KAL327", 37.0, 124.0)
        lookup.request("@@@@", 37.0, 124.0)        # anonymous: ignored
        assert lookup.get("QTR859") is None
        assert lookup.fetch_pending() == 3
        assert lookup.get("QTR859").destination == "OTHH"
        lookup.request("QTR859", 37.58, 126.28)    # cached: not asked again
        assert lookup.fetch_pending() == 0
    finally:
        server.shutdown()
    planes = _Handler.bodies[0]["planes"]
    assert {p["callsign"] for p in planes} == {"QTR859", "KAL327"}
    assert {"lat", "lng"} <= set(planes[0])
