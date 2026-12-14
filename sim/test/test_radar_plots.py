"""
Simulated radar sites -> PlotBatch (sim.radar_plots): the simulator side
of the observation boundary.
"""

from uuid import uuid4

from bus import v1
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from operations.radar_sites import RadarSite
from sim.radar_plots import SIM_ADDRESS_BASE, RadarPlotGenerator

SITE_A = RadarSite("AAA", "A", 36.0, 127.0, 1000.0, phase_s=0.0)
SITE_B = RadarSite("BBB", "B", 36.0, 128.5, 1000.0, phase_s=5.0)


def state(lat=36.3, lon=127.6, alt=25_000.0, hdg=90.0, gs=0.0, vs=0.0):
    return AircraftState(location=Location(lat, lon, alt), heading=hdg, ground_speed=gs, vertical_speed=vs)


def columns(batch: v1.PlotBatch) -> dict:
    names = ("sac", "sic", "detect_time_s", "rho_nm", "theta_deg", "lat_deg", "lon_deg", "mode3a", "mode_c_ft",
             "mode_s", "valid", "heading_deg", "ground_speed_kt", "vertical_rate_fpm")
    return {n: getattr(batch, n) for n in names}


def test_batch_columns_line_up_and_carry_site_and_address() -> None:
    gen = RadarPlotGenerator(sites=(SITE_A, SITE_B), seed=1)
    a, b = uuid4(), uuid4()
    batches = [gen.generate({a: state(), b: state(lat=36.5, vs=-1200.0)}, float(t), tick=t) for t in range(30)]
    total = 0
    for t, batch in enumerate(batches):
        cols = columns(batch)
        assert len({len(v) for v in cols.values()}) == 1
        assert batch.stamp.tick == t and batch.stamp.time_s == float(t)
        total += len(batch.mode_s)
    assert total > 10
    assert {gen.address_of(a), gen.address_of(b)} == {SIM_ADDRESS_BASE, SIM_ADDRESS_BASE + 1}
    every = [x for batch in batches for x in zip(batch.sac, batch.sic)]
    assert set(every) == {(0, 1), (0, 2)}
    assert {s.code for s in gen.sensor_status()} == {"AAA", "BBB"}
    assert all(v & v1.PLOT_MODES_VALID and v & v1.PLOT_MODEC_VALID for batch in batches for v in batch.valid)


def test_a_new_target_is_first_plotted_when_a_beam_passes_it() -> None:
    # phase 0-3d (T5): no immediate plot for track initiation
    gen = RadarPlotGenerator(sites=(SITE_A, SITE_B), seed=1)
    aircraft = uuid4()
    batches = [gen.generate({aircraft: state(lon=127.2)}, float(t), tick=t) for t in range(13)]
    assert len(batches[0].mode_s) == 0
    first = next(t for t, b in enumerate(batches) if b.mode_s)
    assert 0 < first <= 12                        # within one rotation (12 s)
    assert set(batches[first].sic) <= {1, 2}


def test_mode_c_is_rounded_vertical_rate_reported_no_heading_or_speed() -> None:
    gen = RadarPlotGenerator(sites=(SITE_A,), seed=3)
    aircraft = uuid4()
    batch = next(b for b in (gen.generate({aircraft: state(alt=25_049.0, vs=-1530.0)}, float(t), tick=t)
                             for t in range(13)) if b.mode_s)
    assert batch.mode_c_ft == [25_000]
    assert batch.vertical_rate_fpm == [-1530.0]
    # like CAT048, a plot carries no heading or ground speed (phase 0-3d, T7)
    assert batch.heading_deg == [0.0] and batch.ground_speed_kt == [0.0]


def test_plots_are_deterministic_and_survive_serialisation() -> None:
    aircraft = uuid4()
    truth = {aircraft: state(gs=480.0)}
    first = [RadarPlotGenerator(sites=(SITE_A,), seed=4).generate(truth, 0.0)]
    gen = RadarPlotGenerator(sites=(SITE_A,), seed=4)
    again = [gen.generate(truth, 0.0)]
    assert first == again
    batch = again[0]
    assert v1.PlotBatch.deserialize(batch.serialize()) == batch
