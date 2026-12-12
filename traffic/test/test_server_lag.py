import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from traffic.providers import AdsbLolProvider
from traffic.test.test_live_traffic import SAMPLE


def serve(payload_factory):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = json.dumps(payload_factory()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def fetch(payload_factory):
    server = serve(payload_factory)
    try:
        provider = AdsbLolProvider(circles=[(36.3, 127.8, 250.0)], base_url=f"http://127.0.0.1:{server.server_port}")
        return provider.fetch()
    finally:
        server.shutdown()


def test_report_age_counts_from_the_server_data_time() -> None:
    # the server answers with data that is 4 s old (cached response)
    snapshot = fetch(lambda: dict(SAMPLE, now=(time.time() - 4.0) * 1000.0))
    qtr = next(r for r in snapshot.reports if r.hex == "06a2c4")
    assert snapshot.server_lag_s == pytest.approx(4.0, abs=0.5)
    assert qtr.age_s == pytest.approx(0.9 + 4.0, abs=0.5)        # seen_pos 0.9 s


def test_a_far_off_server_clock_is_ignored() -> None:
    snapshot = fetch(lambda: dict(SAMPLE, now=(time.time() - 3600.0) * 1000.0))
    qtr = next(r for r in snapshot.reports if r.hex == "06a2c4")
    assert qtr.age_s == pytest.approx(0.9)
    assert snapshot.server_lag_s == 0.0
