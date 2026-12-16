"""
The golden check's tolerant comparison (tools.golden_check compare
--tolerant, phase 0-6c1): events exactly, numbers within tolerances,
borderline cases apart.
"""

import json
from pathlib import Path

from tools import golden_check


def write_log(path: Path, records: list[dict]) -> Path:
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    return path


def session(lat: float = 36.5, kind: str = "TURN_STARTED", first: str = "1.1", second: str = "1.2",
            cause: str | None = None, count: int = 3) -> list[dict]:
    return [
        {"type": "header", "schema_version": "1.5", "created_utc": "now"},
        {"type": "event", "id": first, "tick": 1, "time": 1.0, "kind": "COMMAND_EXECUTED", "source": "WAO1",
         "target": "VIPER11", "data": {"callsign": "VIPER11", "heading": 270.0}},
        {"type": "event", "id": second, "tick": 1, "time": 1.0, "kind": kind, "source": None, "target": "VIPER11",
         "cause": first if cause is None else cause, "data": {"callsign": "VIPER11", "count": count}},
        {"type": "radar", "tick": 4, "time": 4.0, "tracks": [{"callsign": "VIPER11", "lat": lat, "alt_ft": 25000}]},
        {"type": "footer", "completed": True},
    ]


def test_numbers_within_their_tolerance_match(tmp_path) -> None:
    a = write_log(tmp_path / "a.jsonl", session(lat=36.5))
    assert golden_check._tolerant_difference(a, write_log(tmp_path / "b.jsonl", session(lat=36.50001))) is None
    diff = golden_check._tolerant_difference(a, write_log(tmp_path / "c.jsonl", session(lat=36.50003)))
    assert diff is not None and "tracks[0].lat" in diff
    # the exact comparison still tells them apart
    assert golden_check._first_difference(a, tmp_path / "b.jsonl") is not None


def test_last_digit_of_the_rounding_and_heading_wrap_match() -> None:
    assert golden_check._value_difference({"lat": 36.45709}, {"lat": 36.45708}) is None
    assert golden_check._value_difference({"hdg": 359.9}, {"hdg": 0.0}) is None
    assert golden_check._value_difference({"hdg": 359.7}, {"hdg": 0.0}) is not None
    assert golden_check._value_difference({"fuel_min": 86.8}, {"fuel_min": 86.7}) is None
    assert golden_check._value_difference({"flag": True}, {"flag": 1}) is not None
    assert golden_check._value_difference({"time": 1.0}, {"time": 1.000001}) is not None


def test_events_must_match_exactly(tmp_path) -> None:
    a = write_log(tmp_path / "a.jsonl", session())
    kind = golden_check._tolerant_difference(a, write_log(tmp_path / "b.jsonl", session(kind="CLIMB_STARTED")))
    assert kind is not None and "TURN_STARTED != CLIMB_STARTED" in kind
    count = golden_check._tolerant_difference(a, write_log(tmp_path / "c.jsonl", session(count=4)))
    assert count is not None and "data.count" in count        # a whole number of unknown meaning: exactly


def test_event_ids_are_compared_by_their_order(tmp_path) -> None:
    a = write_log(tmp_path / "a.jsonl", session())
    renumbered = write_log(tmp_path / "b.jsonl", session(first="core:1.1", second="sim:1.1"))
    assert golden_check._tolerant_difference(a, renumbered) is None
    own_cause = write_log(tmp_path / "c.jsonl", session(cause="1.2"))   # caused by itself, not the command
    diff = golden_check._tolerant_difference(a, own_cause)
    assert diff is not None and "cause" in diff


def test_borderline_cases_are_listed_apart(tmp_path, monkeypatch, capsys) -> None:
    for name, lat in (("a", 36.5), ("b", 36.6)):
        folder = tmp_path / name
        folder.mkdir()
        write_log(folder / "near.jsonl", session(lat=lat))
        write_log(folder / "far.jsonl", session(lat=lat))
        (folder / "manifest.jsonl").write_text("".join(
            json.dumps({"name": case, "status": "ok", "parts": "identical"}) + "\n" for case in ("near", "far")))
    borderline = tmp_path / "borderline.json"
    borderline.write_text(json.dumps({"cases": {"near": "STCA boundary"}}))
    monkeypatch.setattr(golden_check, "BORDERLINE_FILE", borderline)
    assert golden_check.compare(str(tmp_path / "a"), str(tmp_path / "b"), tolerant=True) == 1
    out = capsys.readouterr().out
    assert "BORDERLINE near (STCA boundary)" in out and "DIFF far" in out
    assert "match 0, borderline 1, different 1" in out
