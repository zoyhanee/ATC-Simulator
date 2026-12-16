import json
from uuid import UUID

from sim.live_traffic import LiveTrafficManager
from recording.session_recorder import SCHEMA_VERSION, SessionRecorder
from replay.replay_session import ReplaySession
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.wao_scenario import WAOScenario
from traffic.feed import ScheduledFeed
from traffic.reports import TrafficReport
from traffic.test.test_live_traffic import SAMPLE, FakeProvider


class LiveScheduledFeed(ScheduledFeed):
    """Deterministic feed that behaves like a live one (snapshots are recorded)."""

    live = True


def record_live_session(path, ticks=30, parts=False):
    manager = LiveTrafficManager(LiveScheduledFeed(FakeProvider([SAMPLE]), interval_s=10.0), clock=lambda: 1000.0)
    engine = SimulationEngine(world=World(), scenario=WAOScenario(live_traffic=manager))
    recorder = SessionRecorder(str(path), scenario="WAO1", seed=7, position="WAO1", controller="HUMAN",
                               metadata={"civil_traffic": "LIVE", "session": engine.world.operations.session_config},
                               parts=parts)
    engine.recorder = recorder
    for _ in range(ticks):
        engine.tick()
    recorder.close(engine.result())
    return [json.loads(line) for line in open(path, encoding="utf-8")]


def test_header_declares_schema_and_model_fidelity(tmp_path) -> None:
    records = record_live_session(tmp_path / "s.jsonl", ticks=2)
    header = records[0]
    assert header["schema_version"] == SCHEMA_VERSION == "1.5"
    models = header["models"]
    assert models["aircraft_performance"] == "PLACEHOLDER"
    assert models["wind"] == "NONE"
    assert models["civil_traffic_truth"] == "ADSB_DEAD_RECKONED"


def test_radar_tracks_carry_stable_id_and_truth_source(tmp_path) -> None:
    records = record_live_session(tmp_path / "s.jsonl")
    sweeps = [r for r in records if r["type"] == "radar"]
    assert len(sweeps) >= 5
    ids_by_callsign = {}
    for sweep in sweeps:
        for track in sweep["tracks"]:
            UUID(track["id"])
            assert track["src"] in ("SIM", "ADSB")
            # the id of a track never changes during the session
            assert ids_by_callsign.setdefault(track["callsign"], track["id"]) == track["id"]
            if track["src"] == "ADSB":
                assert track["hex"] in ("06a2c4", "71be15")
                assert track["category"] == "CIVIL"
                # dead-reckoned no longer than one feed interval + report age
                assert 0.0 <= track["rpt_age_s"] <= 11.0
            else:
                assert "hex" not in track
    adsb = [t for s in sweeps for t in s["tracks"] if t["src"] == "ADSB"]
    assert {t["callsign"] for t in adsb} == {"QTR807", "KAL327"}
    # the dead-reckoning span grows between snapshots and resets on a new one
    kal = [t["rpt_age_s"] for s in sweeps for t in s["tracks"] if t["callsign"] == "KAL327"]
    assert max(kal) > min(kal)


def test_replay_verify_matches_tracks_by_id(tmp_path) -> None:
    path = tmp_path / "s.jsonl"
    record_live_session(path, ticks=40)
    report = ReplaySession(str(path)).verify()
    assert report.radar_sweeps >= 10
    assert report.missing_tracks == 0
    assert report.max_position_error_nm < 1e-3


def test_military_flag_survives_snapshot_rows() -> None:
    report = TrafficReport("ae1234", "", 37.0, 127.0, 30000, 400, 10, 0, "C17", "", 0.5, True, "4321")
    row = report.to_row()
    assert len(row) == 13
    assert TrafficReport.from_row(row).military is True
    # rows recorded before schema 1.4 have no flag
    assert TrafficReport.from_row(row[:12]).military is False


def test_radar_network_session_records_sites_and_plot_site(tmp_path) -> None:
    from scenario.sortie_plan import WAOSessionConfig
    from scenario.wao_training_scenario import WAOTrainingScenario

    cfg = WAOSessionConfig(position="WAO1", start_clock_s=10 * 3600, duration_s=600, seed=3)
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=cfg))
    ops = engine.world.operations
    path = tmp_path / "net.jsonl"
    engine.recorder = SessionRecorder(str(path), scenario="WAO1", seed=3, position="WAO1", controller="HUMAN",
                                      metadata={"session": ops.session_config})
    for _ in range(120):
        engine.tick()
    engine.recorder.close(engine.result())
    records = [json.loads(line) for line in open(path, encoding="utf-8")]
    session = records[0]["metadata"]["session"]
    assert session["observation"] == "RADAR_NET"
    codes = {site["code"] for site in session["radar_sites"]}
    assert {"YMS", "PPS", "HBS", "ULD"} <= codes
    seen = [t["seen"] for r in records if r["type"] == "radar" for t in r["tracks"] if t.get("seen")]
    assert seen and all(s["site"] in codes for s in seen)
    report = ReplaySession(str(path)).verify()
    assert report.ok and report.seen_compared > 0
