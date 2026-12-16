import pytest

from knowledge.geodesy import distance_nm, location_in_polygon
from knowledge.location import Location
from operations.chart import load_chart
from operations.data.korea_mcrc import build_airspace, transit_altitude
from operations.operations import Operations
from operations.runway import (
    SurfaceWind,
    departure_handoff_point,
    find_direction,
    inside_tca,
    runway_directions,
    select_active,
)
from runtime.sim_event import EventKind
from runtime.world import World
from scenario.wao_scenario import WAO1_MOAS, WAOScenario
from tools.build_airspace_data import dms, parse_altitude, parse_lateral


def test_chart_contains_published_airspace() -> None:
    chart = load_chart()
    ids = {a.identifier for a in chart.military_areas}
    assert {"MOA 1", "MOA 88", "MOA 80", "ACMI A"} <= ids
    assert chart.route("G597") is not None
    assert chart.route("Y711") is not None
    assert chart.tca("Haemi TCA") is not None
    assert any(a.identifier == "RK P73" for a in chart.prd)
    # official KADIZ starts at 3900N 12330E
    assert chart.kadiz[0] == (39.0, 123.5)


def test_moa_limits_from_eaip() -> None:
    chart = load_chart()
    moa1 = chart.area("MOA 1")
    assert moa1.top_ft == 50000.0
    assert moa1.bottom_ft == 10000.0
    moa5 = chart.area("MOA 5")
    assert len(moa5.layers) == 2


def test_dms_parsing() -> None:
    assert dms("372449", "N") == pytest.approx(37.41361, abs=1e-4)
    assert dms("1265542", "E") == pytest.approx(126.92833, abs=1e-4)
    assert dms("3900", "N") == 39.0
    assert dms("373114.0", "N") == pytest.approx(37.52056, abs=1e-4)


def test_parse_altitude() -> None:
    assert parse_altitude("FL 400 / 10 000 ft AMSL") == (40000.0, 10000.0)
    assert parse_altitude("9 000 ft AMSL / 3 000 ft AGL") == (9000.0, 3000.0)
    assert parse_altitude("UNL/GND") == (99900.0, 0.0)


def test_parse_circle_area() -> None:
    polys, approx = parse_lateral(
        "A circle radius 5 NM centered on 372010N 1273552E", [], "R17"
    )
    assert len(polys) == 1 and not approx
    center = Location(37.33611, 127.59778)
    for lat, lon in polys[0]:
        assert distance_nm(center, Location(lat, lon)) == pytest.approx(5.0, abs=0.01)


def test_runway_selection_prefers_headwind() -> None:
    aerodrome = load_chart().aerodromes["RKSW"]
    assert select_active(aerodrome, SurfaceWind(330.0, 15.0)).label == "33L/33R"
    assert select_active(aerodrome, SurfaceWind(150.0, 15.0)).label == "15L/15R"
    directions = {d.label for d in runway_directions(aerodrome)}
    assert {"15L/15R", "33L/33R"} <= directions


def test_calm_wind_keeps_current_runway() -> None:
    aerodrome = load_chart().aerodromes["RKTP"]
    assert select_active(aerodrome, SurfaceWind(0.0, 1.0), "21L/21R").label == "21L/21R"


def test_departure_handoff_is_outside_tca_or_capped() -> None:
    chart = load_chart()
    aerodrome = chart.aerodromes["RKSW"]
    tca = chart.tca("OSAN TCA")
    direction = find_direction(aerodrome, "33L")
    target = Location(36.53, 126.45)
    point, heading = departure_handoff_point(direction, target, tca)
    assert not inside_tca(point, tca) or distance_nm(aerodrome.location, point) > 20.0
    assert 0.0 <= heading < 360.0


def test_assignable_moas_and_holding_fix_outside_board_moas() -> None:
    airspace = build_airspace(WAO1_MOAS)
    assert set(airspace.moas) == set(WAO1_MOAS)
    for moa in airspace.moas.values():
        assert transit_altitude(moa) >= 14000.0
        for other in airspace.moas.values():
            assert not location_in_polygon(moa.holding_fix.location, other.polygon), (
                moa.identifier, other.identifier
            )


def test_instructor_can_override_and_restore_active_runway() -> None:
    world = World()
    scenario = WAOScenario()
    scenario.initialize(world)
    operations = Operations.from_plan(scenario.plan)          # the core builds it from the plan (phase 0-6c5b)
    auto = operations.runways["SEOSAN"].active.label
    other = "21L/21R" if auto == "03L/03R" else "03L/03R"

    operations.set_active_runway(world, "SEOSAN", other)
    assert operations.runways["SEOSAN"].active.label == other
    assert operations.runways["SEOSAN"].manual

    operations.set_active_runway(world, "SEOSAN", None)
    assert operations.runways["SEOSAN"].active.label == auto
    events = [e for e in world.drain_events() if e.kind == EventKind.ACTIVE_RUNWAY_CHANGED]
    assert len(events) == 2


def test_departures_spawn_on_active_runway_side() -> None:
    world = World()
    scenario = WAOScenario()
    scenario.initialize(world)
    operations = Operations.from_plan(scenario.plan)
    moa = operations.airspace.moas["MOA 88"]
    location_03, _, limit, label = operations.departure_geometry("SEOSAN", moa)
    operations.set_active_runway(world, "SEOSAN", "21L/21R" if label == "03L/03R" else "03L/03R")
    location_21, _, _, label_21 = operations.departure_geometry("SEOSAN", moa)
    assert label_21 != label
    assert distance_nm(location_03, location_21) > 1.0
    assert limit == 14000.0  # Haemi TCA top 14 500 ft


def test_first_turn_after_pattern_exit_is_left_by_default() -> None:
    from knowledge.geodesy import distance_nm, initial_bearing_deg
    from knowledge.location import Location
    from operations.data.korea_mcrc import FIRST_TURN_OVERRIDES, first_turn
    from operations.runway import turn_onto_course

    assert first_turn("SUWON") == "L" and first_turn("SEOSAN") == "L"
    start = Location(37.0, 127.0)
    east = Location(37.0, 128.0)
    # heading north, destination east: a left first turn swings 270 deg
    left = turn_onto_course(start, 0.0, east, "L", 1.0)
    right = turn_onto_course(start, 0.0, east, "R", 1.0)
    assert initial_bearing_deg(start, left) == pytest.approx(225, abs=8)
    assert initial_bearing_deg(start, right) == pytest.approx(45, abs=8)
    assert distance_nm(start, left) == pytest.approx(2 ** 0.5, abs=0.15)
    # already on course: no turn
    assert turn_onto_course(start, 90.0, east, "L", 1.0) == start
    assert FIRST_TURN_OVERRIDES == {}


def test_suwon_flies_f5():
    from knowledge.aircraft_performance import get_performance
    from scenario.sortie_generator import generate_day_plan

    plan = generate_day_plan("NORMAL", 3)
    assert {e.aircraft_type for e in plan.for_base("SUWON")} <= {"F5E", "F5F"}
    perf = get_performance("F5E")
    assert perf.bank_angle_deg == 60.0 and 450 <= perf.cruise_speed_at(14000) <= 600
