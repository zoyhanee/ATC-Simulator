import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from knowledge.aircraft_category import AircraftCategory
from knowledge.geodesy import distance_nm
from knowledge.location import Location
from sim.live_traffic import LiveTrafficManager
from recording.session_recorder import SessionRecorder
from runtime.sim_event import EventKind
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.wao_scenario import WAOScenario
from traffic.feed import ScheduledFeed, ThreadedFeed
from traffic.providers import AdsbLolProvider, JsonlReplayProvider
from traffic.reports import TrafficSnapshot, is_civil, parse_adsb_v2

# Shape of a real api.adsb.lol /v2/lat/../lon/../dist/.. response
SAMPLE = {
    "now": 1795189568501,
    "ac": [
        {"hex": "06a2c4", "type": "adsb_icao", "flight": "QTR807  ", "r": "A7-BEB", "t": "B77W",
         "alt_baro": 30100, "gs": 415.5, "track": 236.88, "baro_rate": 0, "squawk": "6172",
         "lat": 36.884766, "lon": 123.456116, "seen_pos": 0.9, "dbFlags": 0},
        {"hex": "71be15", "type": "adsb_icao", "flight": "KAL327  ", "r": "HL7203", "t": "A333",
         "alt_baro": 22350, "gs": 420.0, "track": 90.0, "baro_rate": -1200,
         "lat": 37.40, "lon": 125.67, "seen_pos": 0.7},
        {"hex": "ae1234", "type": "adsb_icao", "flight": "@@@@@@@@", "t": "GLEX",
         "alt_baro": 38000, "gs": 400, "track": 10, "lat": 37.38, "lon": 126.85,
         "seen_pos": 0, "dbFlags": 1},
        {"hex": "71c001", "flight": "", "alt_baro": "ground", "lat": 37.56, "lon": 126.80, "gs": 0},
        {"hex": "71c002", "flight": "TWB301", "alt_baro": 12000},
    ],
}


class FakeProvider:
    name = "fake"

    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = 0

    def fetch(self):
        payload = self.payloads[min(self.calls, len(self.payloads) - 1)]
        self.calls += 1
        return TrafficSnapshot(source=self.name, fetched_at=1000.0, reports=parse_adsb_v2(payload))


def test_parse_skips_ground_and_positionless() -> None:
    reports = parse_adsb_v2(SAMPLE)
    assert [r.hex for r in reports] == ["06a2c4", "71be15", "ae1234"]
    qtr = reports[0]
    assert qtr.callsign == "QTR807"
    assert qtr.aircraft_type == "B77W"
    assert qtr.altitude_ft == 30100


def test_civil_filter_drops_military_and_anonymous() -> None:
    reports = parse_adsb_v2(SAMPLE)
    assert [r.hex for r in reports if is_civil(r)] == ["06a2c4", "71be15"]


def make_engine(feed, max_age_s=60.0):
    manager = LiveTrafficManager(feed, max_age_s=max_age_s, clock=lambda: 1000.0)
    engine = SimulationEngine(world=World(), scenario=WAOScenario(live_traffic=manager))
    return engine, manager


def civil(engine):
    return [a for a in engine.world.aircraft() if a.category is AircraftCategory.CIVIL]


def test_live_traffic_replaces_scripted_civil_and_is_owned_by_acc() -> None:
    engine, manager = make_engine(ScheduledFeed(FakeProvider([SAMPLE]), interval_s=10.0))
    engine.tick()

    aircraft = {a.callsign: a for a in civil(engine)}
    assert set(aircraft) == {"QTR807", "KAL327"}
    ops = engine.world.operations
    assert all(ops.handoff.owner(a.id) == "ACC" for a in aircraft.values())
    # trainee has no authority over live civil traffic
    assert not engine.command_processor.authority.has_control(aircraft["QTR807"].id)
    assert manager.filtered_military == 1


def test_position_is_extrapolated_by_report_age() -> None:
    payload = {"ac": [dict(SAMPLE["ac"][1], seen_pos=30.0)]}
    engine, _ = make_engine(ScheduledFeed(FakeProvider([payload])))
    engine.tick()
    kal = civil(engine)[0]
    reported = Location(37.40, 125.67)
    # 30 s at 420 kt (~3.5 NM) plus one tick of dead reckoning
    moved = distance_nm(reported, kal.state.location)
    assert moved == pytest.approx(420 * 31 / 3600, abs=0.2)
    assert kal.state.location.altitude == pytest.approx(22350 - 1200 * 31 / 60, abs=25)


def test_tracks_are_updated_not_duplicated_and_expire() -> None:
    moved = {"ac": [dict(SAMPLE["ac"][1], lon=125.80)]}
    feed = ScheduledFeed(FakeProvider([SAMPLE, moved, {"ac": []}]), interval_s=10.0)
    engine, manager = make_engine(feed, max_age_s=25.0)

    engine.tick()
    assert len(civil(engine)) == 2
    for _ in range(10):
        engine.tick()
    assert len(civil(engine)) == 2            # QTR not refreshed yet but < 25 s
    kal = next(a for a in civil(engine) if a.callsign == "KAL327")
    assert kal.state.location.longitude > 125.79

    events = []
    for _ in range(40):
        events += engine.tick().events
    assert civil(engine) == []
    removed = [e for e in events if getattr(e, "kind", None) == EventKind.AIRCRAFT_REMOVED]
    assert {e.data["callsign"] for e in removed} == {"QTR807", "KAL327"}


def test_live_session_can_be_replayed_deterministically(tmp_path) -> None:
    path = tmp_path / "live.jsonl"
    feed = ThreadedFeed(FakeProvider([SAMPLE]), interval_s=2.0)
    manager = LiveTrafficManager(feed, clock=lambda: 1000.0)
    engine = SimulationEngine(world=World(), scenario=WAOScenario(live_traffic=manager))
    recorder = SessionRecorder(str(path), scenario="WAO1", seed=7, position="WAO1", controller="HUMAN")
    engine.recorder = recorder
    manager.start()
    deadline = time.time() + 5
    while not civil(engine) and time.time() < deadline:
        engine.tick()
        time.sleep(0.01)
    manager.stop()
    for _ in range(5):
        engine.tick()
    recorded = {a.callsign: (a.state.location.latitude, a.state.location.longitude) for a in civil(engine)}
    recorder.close(engine.result())
    assert recorded

    replay = LiveTrafficManager(ScheduledFeed(JsonlReplayProvider(str(path))))
    engine2 = SimulationEngine(world=World(), scenario=WAOScenario(live_traffic=replay))
    for _ in range(engine.clock.tick):
        engine2.tick()
    replayed = {a.callsign: (a.state.location.latitude, a.state.location.longitude) for a in civil(engine2)}
    assert replayed.keys() == recorded.keys()
    for callsign in recorded:
        assert replayed[callsign] == pytest.approx(recorded[callsign], abs=1e-6)


class _Handler(BaseHTTPRequestHandler):
    requests = []

    def do_GET(self):  # noqa: N802
        _Handler.requests.append(self.path)
        body = json.dumps(SAMPLE).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_adsb_lol_provider_over_http() -> None:
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        provider = AdsbLolProvider(
            circles=[(36.3, 127.8, 250.0), (32.3, 126.3, 300.0)],
            base_url=f"http://127.0.0.1:{server.server_port}",
        )
        snapshot = provider.fetch()
    finally:
        server.shutdown()

    assert _Handler.requests == [
        "/v2/lat/36.3000/lon/127.8000/dist/250",
        "/v2/lat/32.3000/lon/126.3000/dist/250",  # radius capped at 250 NM
    ]
    # merged & deduplicated across circles
    assert sorted(r.hex for r in snapshot.reports) == ["06a2c4", "71be15", "ae1234"]
    assert snapshot.source == "adsb.lol"


def test_feed_errors_are_reported_not_raised() -> None:
    class Broken:
        name = "broken"

        def fetch(self):
            raise OSError("network unreachable")

    feed = ScheduledFeed(Broken())
    engine, manager = make_engine(feed)
    engine.tick()
    assert manager.status.ok is False
    assert "network unreachable" in manager.status.message


def test_identity_defaults_by_icao_hex_block() -> None:
    from knowledge.identity import default_civil_identity

    assert default_civil_identity("71be15", "KAL327") == "F"   # Korea
    assert default_civil_identity("860123", "JAL91") == "J"    # Japan
    assert default_civil_identity("780a1b", "CES581") == "C"   # China
    assert default_civil_identity("150001", "AFL250") == "R"   # Russia
    assert default_civil_identity("720001", "") == "N"         # North Korea
    assert default_civil_identity("06a2c4", "QTR807") == "T"   # other foreign
    assert default_civil_identity(None, "JJA1301") == "F"      # by airline prefix


def test_live_tracks_get_identity_and_route() -> None:
    from traffic.routes import RouteInfo

    class Routes:
        def __init__(self):
            self.asked = []

        def request(self, callsign, lat, lon):
            self.asked.append(callsign)

        def get(self, callsign):
            return RouteInfo("RKSI", "OTHH", True) if callsign == "QTR807" else None

        def start(self):
            pass

        def stop(self):
            pass

    routes, core_routes = Routes(), Routes()        # the simulator's and the core's own lookup (phase 0-6c4d)
    manager = LiveTrafficManager(ScheduledFeed(FakeProvider([SAMPLE])), routes=routes, clock=lambda: 1000.0)
    engine = SimulationEngine(world=World(), scenario=WAOScenario(live_traffic=manager), route_lookup=core_routes)
    engine.tick()
    ops = engine.world.operations
    aircraft = {a.callsign: a for a in civil(engine)}
    assert ops.identity_of(aircraft["KAL327"].id) == "F"
    assert ops.identity_of(aircraft["QTR807"].id) == "T"
    assert aircraft["QTR807"].metadata["destination"] == "OTHH"
    assert "KAL327" in routes.asked and "KAL327" in core_routes.asked
    info = ops.track_info(aircraft["QTR807"])
    assert info.destination == "OTHH" and info.identity == "T"


def test_set_identity_command_is_recorded() -> None:
    from commands.identity_command import SetIdentityCommand

    engine = SimulationEngine(world=World(), scenario=WAOScenario())
    for _ in range(130):
        engine.tick()
    falcon = next(a for a in engine.world.aircraft() if a.callsign == "FALCON01")
    assert engine.world.operations.identity_of(falcon.id) == "F"
    engine.submit_command(SetIdentityCommand(aircraft_id=falcon.id, code="A", issuer="WAO1"))
    result = engine.tick()
    assert result.command_results[0].success
    assert engine.world.operations.identity_of(falcon.id) == "A"
    changed = [e for e in result.events if getattr(e, "kind", None) == EventKind.TRACK_IDENTITY_CHANGED]
    assert changed and changed[0].data["identity"] == "A"
    engine.submit_command(SetIdentityCommand(aircraft_id=falcon.id, code="Z", issuer="WAO1"))
    assert engine.tick().command_results[0].success is False
