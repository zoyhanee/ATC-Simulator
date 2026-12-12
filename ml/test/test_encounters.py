import argparse
import json

import pytest

from knowledge.geodesy import destination
from knowledge.location import Location
from ml.dataset import SessionLog, track_points
from ml.encounters import SessionGrid, evaluate_session, summarize
from recording.test.test_session_recorder import record_live_session
from replay.replay_session import ReplaySession
from tools import eval_conflicts
from tools.run_headless import run as run_headless
from traffic.providers import CollectorReplayProvider, JsonlReplayProvider, open_replay_provider


def flight(track_id, callsign, category, owner, start, heading, gs, alt, vs=0.0, cfl=None, seconds=300, step=4):
    """track_points rows of a straight flight seen without error."""
    rows, location, altitude = [], start, alt
    for i in range(0, seconds + 1, step):
        if cfl is not None and vs:
            altitude = min(alt + vs / 60.0 * i, cfl) if vs > 0 else max(alt + vs / 60.0 * i, cfl)
        else:
            altitude = alt + vs / 60.0 * i
        current_vs = vs if cfl is None or altitude != cfl else 0.0
        rows.append({
            "t": float(i), "track_id": track_id, "callsign": callsign, "category": category, "owner": owner,
            "lat": location.latitude, "lon": location.longitude, "alt_ft": altitude,
            "seen": True, "seen_lat": location.latitude, "seen_lon": location.longitude, "seen_alt_ft": altitude,
            "seen_hdg_deg": heading, "seen_gs_kt": gs, "seen_vs_fpm": current_vs, "seen_age_s": 0.0,
            "cfl_ft": cfl,
        })
        location = destination(location, heading, gs * step / 3600.0)
    return rows


WEST = Location(36.0, 127.0)
EAST = destination(WEST, 90.0, 30.0)          # 30 NM east


def evaluate(rows):
    return evaluate_session(SessionGrid(rows, "WAO1"), lookahead_s=120.0)


def test_head_on_conflict_is_warned_ahead() -> None:
    rows = flight("a", "FALCON A", "MILITARY", "WAO1", WEST, 90.0, 450.0, 20000.0) + \
        flight("b", "KAL1", "CIVIL", "ACC", EAST, 270.0, 450.0, 20000.0)
    result = evaluate(rows)
    losses = result["losses"]["stca_cv"]
    assert len(losses) == 1 and losses[0]["intruder"] == "CIVIL"
    # 25 NM to close at 900 kt = 100 s: flagged from the first sweep on
    assert losses[0]["warned"] and losses[0]["warning_s"] >= 90.0
    rates = summarize([result])["predictors"]["stca_cv"]["pair_sweeps"]["CIVIL"]
    assert rates["precision"] == 1.0 and rates["recall"] == 1.0


def test_vertically_separated_traffic_is_no_conflict() -> None:
    rows = flight("a", "FALCON A", "MILITARY", "WAO1", WEST, 90.0, 450.0, 20000.0) + \
        flight("b", "KAL1", "CIVIL", "ACC", EAST, 270.0, 450.0, 22000.0)
    result = evaluate(rows)
    counts = result["counts"]["stca_cv"]["CIVIL"]
    assert counts["tn"] > 0 and counts.get("tp", 0) == counts.get("fp", 0) == counts.get("fn", 0) == 0
    assert result["losses"]["stca_cv"] == []


def test_only_the_trainee_aircraft_are_probed() -> None:
    rows = flight("a", "FALCON A", "MILITARY", "WC-MOA 1", WEST, 90.0, 450.0, 20000.0) + \
        flight("b", "KAL1", "CIVIL", "ACC", EAST, 270.0, 450.0, 20000.0)
    result = evaluate(rows)
    assert sum(sum(c.values()) for c in result["counts"]["stca_cv"].values()) == 0


def test_cleared_level_stops_the_predicted_climb() -> None:
    # climbing 3 000 ft/min to FL190 under a crossing aircraft level at FL210
    rows = flight("a", "FALCON A", "MILITARY", "WAO1", WEST, 90.0, 450.0, 18000.0, vs=3000.0, cfl=19000.0) + \
        flight("b", "KAL1", "CIVIL", "ACC", EAST, 270.0, 450.0, 21000.0)
    result = evaluate(rows)
    counts = result["counts"]["stca_cv"]["CIVIL"]
    assert counts.get("fp", 0) == 0 and counts["tn"] > 0


def test_replay_providers_start_offset(tmp_path) -> None:
    session = tmp_path / "live.jsonl"
    record_live_session(session, ticks=40)
    full = JsonlReplayProvider(str(session))
    later = open_replay_provider(str(session), start_s=15.0)
    assert isinstance(later, JsonlReplayProvider) and len(later.snapshots) < len(full.snapshots)
    assert later.snapshots[0].sim_time >= 0.0

    collector = tmp_path / "adsb.jsonl"
    lines = [{"type": "header", "schema": "adsb-raw/1"}] + [
        {"type": "snapshot", "provider": "fake", "fetched_at": 1000.0 + 10 * i, "aircraft": []} for i in range(6)]
    collector.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    provider = open_replay_provider(str(collector), start_s=20.0)
    assert isinstance(provider, CollectorReplayProvider)
    assert [s.sim_time for s in provider.snapshots] == [0.0, 10.0, 20.0, 30.0]


def test_headless_open_loop_session_with_recorded_civil_traffic(tmp_path) -> None:
    civil = tmp_path / "live.jsonl"
    record_live_session(civil, ticks=40)
    out = str(tmp_path / "enc.jsonl")
    args = argparse.Namespace(script=False, start="09:00", position="WAO1", difficulty="HARD", duration=6.0,
                              plan=None, observation="RADAR", civil=str(civil), civil_start=0.0,
                              no_separation=True)
    run_headless(args, 1, out, verbose=False)
    log = SessionLog(out)
    assert log.header["metadata"]["agent"]["resolve_conflicts"] is False
    assert log.header["metadata"]["civil_traffic"] == "REPLAY"
    assert log.has_live_traffic                           # snapshots recorded in the new log
    assert all(e["data"].get("objective") != "SEPARATION" for e in log.events if e["kind"] == "DECISION_MADE")
    rows, _ = track_points(log, replay=False)
    assert {r["src"] for r in rows if r["category"] == "CIVIL"} == {"ADSB"}
    assert ReplaySession(out).verify().ok

    report = tmp_path / "eval.json"
    assert eval_conflicts.main([out, "--out", str(report)]) == 0
    summary = json.loads(report.read_text(encoding="utf-8"))
    assert summary["sessions"][0]["open_loop"] is True
    assert "stca_cv" in summary["predictors"]


def test_a_pair_in_conflict_from_the_start_is_counted_apart() -> None:
    near = destination(WEST, 90.0, 3.0)
    rows = flight("a", "FALCON A", "MILITARY", "WAO1", WEST, 90.0, 450.0, 20000.0) + \
        flight("b", "KAL1", "CIVIL", "ACC", near, 90.0, 450.0, 20000.0)
    result = evaluate(rows)
    assert result["losses"]["stca_cv"] == []
    assert len(result["appeared_in_conflict"]) == 1
    assert summarize([result])["appeared_in_conflict"][0]["pair"] == ["FALCON A", "KAL1"]
