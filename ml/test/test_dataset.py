import argparse
import json
import os
from uuid import UUID

import pytest

from ml.dataset import SessionLog, adsb_reports, decisions, events, track_points, write_table
from ml.dataset.tables import SCHEMAS
from ml.dataset.writer import read_table
from recording.test.test_session_recorder import record_live_session
from tools import export_dataset
from tools.run_headless import run as run_headless


@pytest.fixture(scope="module")
def ai_session(tmp_path_factory):
    """A 12-minute WAO6 HARD session flown by the rule-based WAO (has decisions)."""
    path = str(tmp_path_factory.mktemp("logs") / "wao6_seed3.jsonl")
    args = argparse.Namespace(script=False, start="09:00", position="WAO6", difficulty="HARD",
                              duration=12.0, plan=None, observation="RADAR")
    run_headless(args, 3, path, verbose=False)
    return SessionLog(path)


@pytest.fixture(scope="module")
def live_session(tmp_path_factory):
    path = tmp_path_factory.mktemp("live") / "live.jsonl"
    record_live_session(path, ticks=40)
    return SessionLog(str(path))


def test_track_points_replay_adds_flight_data_and_matches_log(ai_session) -> None:
    rows, info = track_points(ai_session)
    assert info["intent_source"] == "REPLAY"
    assert info["replay_max_error_nm"] < 1e-3
    assert info["replay_unmatched"] == 0
    recorded = sum(len(s["tracks"]) for s in ai_session.radar)
    assert len(rows) == recorded
    columns = [name for name, _ in SCHEMAS["track_points"]]
    assert all(list(r) == columns for r in rows)
    for row in rows:
        UUID(row["track_id"])
        assert row["src"] == "SIM"
        assert row["truth_quality"] == "SIM_PLACEHOLDER"
    military = [r for r in rows if r["category"] == "MILITARY"]
    assert any(r["phase"] for r in military)
    assert any(r["hold_fix"] or r["nav_fix"] for r in military)
    assert any(r["target_spd_kt"] is not None for r in military)


def test_track_points_log_only_keeps_the_same_columns(ai_session) -> None:
    rows, info = track_points(ai_session, replay=False)
    assert info["intent_source"] == "LOG"
    columns = [name for name, _ in SCHEMAS["track_points"]]
    assert rows and all(list(r) == columns for r in rows)
    assert all(r["phase"] is None and r["track_id"] for r in rows)


def test_adsb_tracks_are_flagged_and_reports_deduplicated(live_session) -> None:
    rows, _ = track_points(live_session)
    adsb = [r for r in rows if r["src"] == "ADSB"]
    assert adsb and all(r["truth_quality"] == "ADSB_DEAD_RECKONED" and r["hex"] for r in adsb)
    assert all(0.0 <= r["rpt_age_s"] <= 11.0 for r in adsb)

    reports, info = adsb_reports(live_session)
    # the fake feed repeats the same two civil reports every poll
    assert {r["hex"] for r in reports} == {"06a2c4", "71be15"}
    assert len(reports) == 2
    assert info["duplicates"] > 0
    assert info["excluded_non_civil"] > 0          # the anonymous military track
    assert all(r["military"] is False for r in reports)
    assert all(r["t_report_sim"] is not None for r in reports)


def test_decisions_link_commands_and_outcomes(ai_session) -> None:
    rows, info = decisions(ai_session)
    made = [e for e in ai_session.events if e["kind"] == "DECISION_MADE"]
    assert info["decisions"] == len(made) > 0
    for row in rows:
        assert row["maker_kind"] == "RULE"
        assert row["objective"]
        assert row["obs_tick"] is not None
        commands = json.loads(row["commands_json"])
        assert row["n_commands"] == len(commands)
        for command in commands:
            assert command["status"] in ("COMPLETED", "CANCELLED", "REJECTED", "OPEN")
    assert any(r["n_commands"] > 0 and r["all_completed"] for r in rows)
    assert any(r["track_id"] for r in rows)


def test_events_carry_ontology_names(ai_session) -> None:
    rows, _ = events(ai_session)
    assert len(rows) == len(ai_session.events)
    decision = next(r for r in rows if r["kind"] == "DECISION_MADE")
    assert decision["ontology"] == "DecisionMade"


@pytest.mark.parametrize("fmt", ["parquet", "jsonl"])
def test_writer_round_trip(tmp_path, ai_session, fmt) -> None:
    if fmt == "parquet":
        pytest.importorskip("pyarrow")
    rows, _ = decisions(ai_session)
    target = write_table(rows, str(tmp_path / "decisions" / "s"), SCHEMAS["decisions"], fmt)
    assert target.endswith(".parquet" if fmt == "parquet" else ".jsonl.gz")
    back = read_table(target)
    assert back == rows
    assert write_table([], str(tmp_path / "empty"), SCHEMAS["decisions"], fmt) is None


def test_export_cli_writes_tables_and_manifest(tmp_path, ai_session, live_session) -> None:
    out = tmp_path / "dataset"
    code = export_dataset.main([ai_session.path, live_session.path, "--out-dir", str(out), "--format", "jsonl"])
    assert code == 0
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    entry = manifest[ai_session.session_id]
    assert entry["models"]["aircraft_performance"] == "PLACEHOLDER"
    assert entry["tables"]["track_points"]["intent_source"] == "REPLAY"
    assert entry["tables"]["decisions"]["rows"] > 0
    assert os.path.exists(entry["tables"]["track_points"]["file"])
    assert manifest[live_session.session_id]["tables"]["adsb_reports"]["rows"] == 2
