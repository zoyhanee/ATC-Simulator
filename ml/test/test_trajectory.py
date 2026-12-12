import json
import math

import numpy as np
import pytest

from knowledge.geodesy import AzimuthalEquidistantProjection, destination
from knowledge.location import Location
from ml.dataset.tables import ADSB_REPORTS_SCHEMA
from ml.dataset.writer import write_table
from ml.trajectory.baselines import BASELINES
from ml.trajectory.evaluate import evaluate, format_report
from ml.trajectory.geo import aeq_xy
from ml.trajectory.samples import TP_SAMPLES_SCHEMA, load_samples, make_samples, split_for, to_arrays
from ml.trajectory.tracks import build_tracks, load_reports
from tools import build_tp_samples, eval_tp_baselines

T0 = 1_797_000_000.0


def synth_reports(hex_id="71c001", seconds=600, every=10.0, start=T0, lat=36.0, lon=127.0, gs=450.0,
                  trk=0.0, turn_dps=0.0, vs=0.0, alt=30000.0, offset=0.0, source="synth"):
    """ADS-B reports of an aircraft flown second by second (constant turn rate and climb)."""
    rows = []
    location, heading = Location(lat, lon), trk
    for second in range(int(seconds) + 1):
        if second % every == 0:
            rows.append({
                "source": source, "hex": hex_id, "callsign": "TEST1", "type": "A320",
                "t_report_epoch": start + second + offset, "lat": location.latitude, "lon": location.longitude,
                "alt_ft": alt + vs / 60.0 * second, "gs_kt": gs, "trk_deg": heading % 360.0, "vs_fpm": vs,
                "age_s": 0.0,
            })
        location = destination(location, heading, gs / 3600.0)
        heading += turn_dps
    return rows


def test_projection_matches_the_simulator_geodesy() -> None:
    projection = AzimuthalEquidistantProjection(Location(36.0, 127.0))
    lats, lons = [36.5, 35.2, 37.9], [127.4, 126.1, 129.0]
    xs, ys = aeq_xy(36.0, 127.0, lats, lons)
    for lat, lon, x, y in zip(lats, lons, xs, ys):
        assert (x, y) == pytest.approx(projection.to_xy(lat, lon), abs=1e-9)


def test_tracks_are_resampled_on_an_aligned_grid_and_cut_at_gaps() -> None:
    first = synth_reports(seconds=200, offset=3.3)
    second = synth_reports(seconds=200, start=T0 + 400, lat=37.0, offset=3.3)
    tracks, stats = build_tracks(first + second)
    assert stats["tracks"] == 2
    for track in tracks:
        assert np.allclose(track.t % 10.0, 0.0)
        assert np.allclose(np.diff(track.t), 10.0)
    # 450 kt north: about 1.25 NM per 10 s step
    steps = np.diff(tracks[0].lat) * 60.0
    assert steps == pytest.approx(450 / 360, rel=0.01)


def test_jumps_and_wrong_times_are_dropped() -> None:
    rows = synth_reports(seconds=300)
    rows[10] = dict(rows[10], lat=rows[10]["lat"] + 0.08)          # 4.8 NM jump
    rows[20] = dict(rows[20], t_report_epoch=rows[20]["t_report_epoch"] - 5.0)   # time 5 s off
    tracks, stats = build_tracks(rows)
    assert stats["outliers"] == 2
    assert stats["tracks"] == 1


def test_a_report_in_two_files_is_kept_once(tmp_path) -> None:
    rows = synth_reports(seconds=100)
    write_table(rows, str(tmp_path / "a"), ADSB_REPORTS_SCHEMA, "jsonl")
    write_table(rows, str(tmp_path / "b"), ADSB_REPORTS_SCHEMA, "jsonl")
    loaded, stats = load_reports([str(tmp_path)])
    assert len(loaded) == len(rows)
    assert stats["duplicates"] == len(rows)


def test_samples_hold_past_and_masked_future() -> None:
    tracks, _ = build_tracks(synth_reports(seconds=290))          # 30 grid points
    rows = make_samples(tracks, past_steps=12, future_steps=60, stride_steps=3, min_future_steps=6)
    assert len(rows) == len(range(11, 24, 3))
    first = rows[0]
    assert first["past_x"][-1] == 0.0 and first["past_y"][-1] == 0.0
    assert first["past_y"][0] < 0                                 # flying north: the past is south
    assert sum(first["future_mask"]) == first["n_future"] == 18
    assert math.isnan(first["future_x"][first["n_future"]])
    assert first["split"] == split_for(first["t0"])
    arrays = to_arrays(rows)
    assert arrays["past_x"].shape == (len(rows), 12)
    assert arrays["future_mask"].shape == (len(rows), 60)


def samples_of(**flight):
    tracks, _ = build_tracks(synth_reports(seconds=900, **flight))
    return to_arrays(make_samples(tracks))


def test_constant_velocity_is_exact_on_a_straight_flight() -> None:
    report = evaluate(samples_of(trk=0.0, vs=1000.0, alt=20000.0))
    for h in ("60", "120", "300", "600"):
        all_ = report["results"]["cv"][h]["all"]
        assert all_["fde_nm"]["n"] > 0
        assert all_["fde_nm"]["mean"] < 0.01
        assert all_["alt_err_ft"]["mean"] < 1.0
    assert report["results"]["cv"]["60"]["CLIMB"]["fde_nm"]["n"] > 0


def test_turn_rate_baseline_wins_in_a_turn() -> None:
    report = evaluate(samples_of(trk=0.0, turn_dps=1.0))
    cv = report["results"]["cv"]["60"]["all"]["fde_nm"]["mean"]
    turn = report["results"]["turn60"]["60"]["all"]["fde_nm"]["mean"]
    assert turn < 0.1 < cv
    groups = report["results"]["cv"]["60"]
    assert groups["TURNING"]["fde_nm"]["n"] == groups["all"]["fde_nm"]["n"]
    assert groups["TURN_AHEAD"]["fde_nm"]["n"] > 0
    assert "turn60" in format_report(report)


def test_stationary_is_the_worst_baseline() -> None:
    report = evaluate(samples_of(trk=45.0))
    errors = {name: report["results"][name]["120"]["all"]["fde_nm"]["mean"] for name in BASELINES}
    assert errors["stationary"] > errors["cv"]


@pytest.mark.parametrize("fmt", ["parquet", "jsonl"])
def test_samples_round_trip(tmp_path, fmt) -> None:
    if fmt == "parquet":
        pytest.importorskip("pyarrow")
    tracks, _ = build_tracks(synth_reports(seconds=400))
    rows = make_samples(tracks)
    path = write_table(rows, str(tmp_path / "tp_samples"), TP_SAMPLES_SCHEMA, fmt)
    back = load_samples(path)
    expected = to_arrays(rows)
    assert np.array_equal(back["future_x"], expected["future_x"], equal_nan=True)
    assert np.array_equal(back["future_mask"], expected["future_mask"])


def test_cli_builds_samples_and_reports_baselines(tmp_path) -> None:
    reports = tmp_path / "adsb_reports"
    rows = synth_reports(seconds=900) + synth_reports(hex_id="71c002", seconds=900, trk=90.0, turn_dps=0.5)
    write_table(rows, str(reports / "synth"), ADSB_REPORTS_SCHEMA, "jsonl")
    out = tmp_path / "tp"
    assert build_tp_samples.main([str(reports), "--out-dir", str(out), "--format", "jsonl"]) == 0
    summary = json.loads((out / "tp_samples.json").read_text(encoding="utf-8"))
    assert summary["samples"] > 0 and summary["samples_full_horizon"] > 0
    assert eval_tp_baselines.main([str(out / "tp_samples.jsonl.gz")]) == 0
    report = json.loads((out / "baseline_all.json").read_text(encoding="utf-8"))
    assert set(report["results"]) == set(BASELINES)
    assert report["results"]["cv"]["600"]["all"]["fde_nm"]["n"] > 0


def test_an_empty_split_is_reported_not_a_crash(tmp_path, capsys) -> None:
    reports = tmp_path / "adsb_reports"
    write_table(synth_reports(seconds=900), str(reports / "synth"), ADSB_REPORTS_SCHEMA, "jsonl")
    out = tmp_path / "tp"
    assert build_tp_samples.main([str(reports), "--out-dir", str(out), "--format", "jsonl"]) == 0
    splits = json.loads((out / "tp_samples.json").read_text(encoding="utf-8"))["splits"]
    empty = next(s for s in ("train", "val", "test") if s not in splits)     # 15 min = one UTC hour
    assert eval_tp_baselines.main([str(out / "tp_samples.jsonl.gz"), "--split", empty]) == 0
    assert "no samples in split" in capsys.readouterr().out
    assert to_arrays([])["future_x"].shape == (0, 0)
