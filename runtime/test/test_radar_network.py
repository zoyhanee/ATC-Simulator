"""
Multi-radar picture (RadarNetworkObservationModel): each long-range
site plots a target once per antenna rotation when it is in range,
above the radar horizon and outside the cone of silence; plots of all
sites update the system track and carry their site.
"""

import json
import statistics
from uuid import uuid4

import pytest

from knowledge.aircraft_state import AircraftState
from knowledge.geodesy import destination
from knowledge.location import Location
from operations.radar_sites import RadarSite, load_radar_sites, sites_from_records
from runtime.observation_model import RadarNetworkObservationModel, make_observation_model

SITE_A = RadarSite("AAA", "A", 36.0, 127.0, 1000.0, phase_s=0.0)
SITE_B = RadarSite("BBB", "B", 36.0, 128.5, 1000.0, phase_s=5.0)


def state(lat=36.3, lon=127.6, alt=25_000.0, hdg=90.0, gs=0.0, **kw):
    return AircraftState(location=Location(lat, lon, alt), heading=hdg, ground_speed=gs, **kw)


def run(model, truth, seconds):
    plots = []
    seen = quality = None
    for t in range(seconds):
        seen, quality = model.observe(truth, float(t))
        plots.extend(model.last_plots)
    return plots, seen, quality


def test_site_geometry_horizon_range_and_cone_of_silence() -> None:
    site = SITE_A
    assert site.height_ft == pytest.approx(1020.0 * 3.28084)
    assert site.horizon_nm(0.0) == pytest.approx(1.23 * site.height_ft ** 0.5)
    assert site.detects(200.0, 30_000.0)
    assert not site.detects(200.0, 2_000.0)          # below the radar horizon
    assert not site.detects(260.0, 40_000.0)         # beyond instrumented range
    assert not site.detects(2.0, 35_000.0)           # straight above: cone of silence
    assert site.detects(10.0, 35_000.0)


def test_one_site_plots_once_per_rotation() -> None:
    model = RadarNetworkObservationModel(sites=(SITE_A,), seed=1)
    aircraft = uuid4()
    plots, seen, quality = run(model, {aircraft: state()}, 61)
    times = [p.time for _a, p in plots]
    # first plotted when the beam passes it (phase 0-3d), then every antenna rotation (12 s)
    assert 0.0 < times[0] <= 12.0 and len(times) == int((60.0 - times[0]) // 12.0) + 1
    assert all(b - a == pytest.approx(12.0) for a, b in zip(times[1:], times[2:]))
    assert all(p.site == "AAA" for _a, p in plots)
    assert quality[aircraft].site == "AAA" and quality[aircraft].coast_s == 36.0
    assert seen[aircraft].location.altitude % 100 == 0


def test_overlapping_sites_refresh_more_often() -> None:
    model = RadarNetworkObservationModel(sites=(SITE_A, SITE_B), seed=1)
    aircraft = uuid4()
    plots, _seen, _quality = run(model, {aircraft: state()}, 121)
    sites = {p.site for _a, p in plots}
    assert sites == {"AAA", "BBB"}
    gaps = [b.time - a.time for (_x, a), (_y, b) in zip(plots, plots[1:])]
    assert statistics.mean(gaps) < 7.0
    plot = plots[-1][1]
    assert plot.range_nm > 0 and 0.0 <= plot.bearing_deg < 360.0


def test_low_target_far_away_is_not_seen_and_tracks_coast_out() -> None:
    model = RadarNetworkObservationModel(sites=(SITE_A,), seed=1)
    far = destination(Location(36.0, 127.0), 90.0, 150.0)
    low, high = uuid4(), uuid4()
    truth = {
        low: state(far.latitude, far.longitude, 1_500.0),
        high: state(far.latitude, far.longitude, 30_000.0),
    }
    _plots, seen, _quality = run(model, truth, 13)
    assert high in seen and low not in seen
    # the high one descends below the horizon: dropped after 36 s without a plot
    truth[high] = state(far.latitude, far.longitude, 1_500.0)
    for t in range(13, 13 + 60):
        seen, _q = model.observe(truth, float(t))
        if t < 13 + 20:
            assert high in seen
    assert high not in seen


def test_noise_grows_with_range_and_is_deterministic() -> None:
    model = RadarNetworkObservationModel(sites=(SITE_A,), seed=4)
    assert model.sigma_at(200.0) > model.sigma_at(20.0) > 0.0
    aircraft = uuid4()
    truth = {aircraft: state(gs=480.0)}
    first, _s, _q = run(model, truth, 40)
    again, _s, _q = run(RadarNetworkObservationModel(sites=(SITE_A,), seed=4), truth, 40)
    assert first == again


def test_default_sites_and_recorded_sites(tmp_path, monkeypatch) -> None:
    sites = load_radar_sites()
    codes = [s.code for s in sites]
    assert {"YMS", "PPS", "HBS", "ULD"} <= set(codes) and len(codes) == len(set(codes))
    assert all(s.rotation_s == 12.0 and s.range_nm == 250.0 for s in sites)
    # recorded records rebuild the same sites (phase included)
    again = sites_from_records([s.to_record() for s in sites])
    assert [(s.code, round(s.phase, 3)) for s in again] == [(s.code, round(s.phase, 3)) for s in sites]
    model = make_observation_model("RADAR_NET", seed=2, radar_sites=[s.to_record() for s in sites[:2]])
    assert [s.code for s in model.sites] == codes[:2]
    # a local file replaces the public list
    path = tmp_path / "sites.json"
    path.write_text(json.dumps({"sites": [{"code": "XXX", "name": "X", "lat": 37, "lon": 127, "elevation_m": 500}],
                                "defaults": {"range_nm": 300, "rotation_s": 10}}))
    monkeypatch.setenv("ATC_SIM_RADAR_SITES", str(path))
    local = load_radar_sites()
    assert [(s.code, s.range_nm, s.rotation_s) for s in local] == [("XXX", 300.0, 10.0)]
    assert make_observation_model("RADAR_NET").sites[0].code == "XXX"


def test_korea_is_covered_at_altitude() -> None:
    model = make_observation_model("RADAR_NET")
    for lat, lon in ((37.5, 127.0), (35.1, 129.0), (33.5, 126.5), (37.5, 130.9), (36.0, 124.5)):
        covering = model.covering(Location(lat, lon, 25_000.0))
        assert len(covering) >= 3, (lat, lon)
