"""
Core radar tracker (core.tracker): system tracks from PlotBatch messages only.
"""

from bus import v1
from core.tracker import RadarTracker

SENSORS = [
    v1.SensorStatus(sac=0, sic=1, code="AAA", name="A", lat_deg=36.0, lon_deg=127.0, elevation_m=1000.0,
                    antenna_m=20.0, range_nm=250.0, rotation_s=12.0, phase_s=0.0, max_elevation_deg=40.0,
                    operational=True),
    v1.SensorStatus(sac=0, sic=2, code="BBB", name="B", lat_deg=36.0, lon_deg=128.5, elevation_m=1000.0,
                    antenna_m=20.0, range_nm=250.0, rotation_s=12.0, phase_s=5.0, max_elevation_deg=40.0,
                    operational=True),
]
VALID = v1.PLOT_MODEC_VALID | v1.PLOT_MODES_VALID


def batch(time: float, plots: list[dict]) -> v1.PlotBatch:
    cols = {n: [] for n in ("sac", "sic", "detect_time_s", "rho_nm", "theta_deg", "lat_deg", "lon_deg", "mode3a",
                            "mode_c_ft", "mode_s", "valid", "heading_deg", "ground_speed_kt", "vertical_rate_fpm")}
    for p in plots:
        row = {"sac": 0, "sic": 1, "detect_time_s": time, "rho_nm": 50.0, "theta_deg": 90.0, "lat_deg": 36.0,
               "lon_deg": 127.5, "mode3a": 0, "mode_c_ft": 25_000, "mode_s": 0xF00000, "valid": VALID,
               "heading_deg": 90.0, "ground_speed_kt": 450.0, "vertical_rate_fpm": 0.0, **p}
        for name, value in row.items():
            cols[name].append(value)
    return v1.PlotBatch(stamp=v1.Stamp(tick=round(time), time_s=time), **cols)


def tracker() -> RadarTracker:
    t = RadarTracker()
    t.set_sensors(SENSORS)
    return t


def test_nearest_site_wins_and_ties_keep_the_first_plot() -> None:
    t = tracker()
    t.update(batch(0.0, [{"sic": 1, "rho_nm": 80.004, "lat_deg": 1.0}, {"sic": 2, "rho_nm": 40.0, "lat_deg": 2.0}]))
    track = t.tracks[0xF00000]
    assert (track.latitude, track.site) == (2.0, "BBB")
    # 40.004 and 40.0 round to the same 0.01 NM: the first plot stays
    t.update(batch(1.0, [{"sic": 1, "rho_nm": 40.004, "lat_deg": 3.0}, {"sic": 2, "rho_nm": 40.0, "lat_deg": 4.0}]))
    assert t.tracks[0xF00000].latitude == 3.0
    assert t.tracks[0xF00000].sigma_nm == t.sigma_at(40.004)


def test_vertical_speed_from_an_older_plot_else_the_reported_rate() -> None:
    t = tracker()
    t.update(batch(0.0, [{"mode_c_ft": 25_000, "vertical_rate_fpm": -1530.0}]))
    assert t.tracks[0xF00000].vertical_speed_fpm == -1500.0          # reported rate, 100 ft/min steps
    t.update(batch(12.0, [{"mode_c_ft": 24_600, "vertical_rate_fpm": 0.0}]))
    assert t.tracks[0xF00000].vertical_speed_fpm == -2000.0          # (24 600 - 25 000) / 12 s


def test_tracks_coast_out_without_plots() -> None:
    t = tracker()
    t.update(batch(0.0, [{}]))
    t.update(batch(36.0, []))
    assert 0xF00000 in t.tracks
    t.update(batch(37.0, []))
    assert t.tracks == {}


def test_plots_without_mode_s_are_not_tracked_yet() -> None:
    t = tracker()
    t.update(batch(0.0, [{"valid": v1.PLOT_MODEC_VALID}]))
    assert t.tracks == {}
