"""
Clearance composer: pending heading / altitude / speed, R/T text,
commands.
"""

from uuid import uuid4

from commands.altitude_command import AltitudeCommand
from commands.heading_command import HeadingCommand
from commands.speed_command import ResumeCruiseCommand, SpeedCommand
from knowledge.aircraft import Aircraft
from knowledge.aircraft_category import AircraftCategory
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from ui.clearance import ClearanceComposer, fmt_level


def aircraft(heading=180.0, altitude=14000.0, kind="KF16"):
    return Aircraft(
        id=uuid4(), callsign="VIPER E", aircraft_type=kind, category=AircraftCategory.MILITARY,
        state=AircraftState(location=Location(36.7, 126.4, altitude), heading=heading,
                            ground_speed=520.0, target_speed=520.0, cruise_speed=True),
    )


def test_fields_start_at_the_current_clearance_and_become_pending() -> None:
    a = aircraft()
    c = ClearanceComposer()
    c.bind(a)
    assert c.unit == "M" and not c.pending
    assert c.shown_heading(a) == 180.0 and c.shown_altitude(a) == 14000.0
    c.nudge_heading(a, -30)
    c.set_turn("L")
    c.nudge_altitude(a, 10000)
    c.nudge_speed(a, -2)
    assert c.pending
    text = c.phraseology(a)
    assert text.startswith("VIPER E, TURN LEFT HEADING 150, CLIMB AND MAINTAIN FL240, MAINTAIN MACH .")
    commands = c.commands(a, "WAO1")
    assert [type(x) for x in commands] == [HeadingCommand, AltitudeCommand, SpeedCommand]
    assert commands[0].turn_direction == "L" and commands[1].altitude == 24000.0 and commands[2].mach is not None


def test_typed_entries() -> None:
    a = aircraft()
    c = ClearanceComposer()
    c.bind(a)
    assert c.apply_text(a, "HDG", "090R") and c.heading == 90.0 and c.turn == "R"
    assert c.apply_text(a, "FL", "180") and c.altitude == 18000.0
    assert c.apply_text(a, "SPD", "M85") and c.mach == 0.85
    assert c.apply_text(a, "SPD", ".9") and c.mach == 0.9
    assert c.apply_text(a, "SPD", "450") and c.speed_kt == 450.0 and c.unit == "KT"
    assert not c.apply_text(a, "FL", "abc")
    assert "MAINTAIN 450 KNOTS" in c.phraseology(a)


def test_cruise_descend_and_selection_change() -> None:
    a = aircraft(altitude=24000.0)
    c = ClearanceComposer()
    c.bind(a)
    c.apply_text(a, "FL", "120")
    c.set_cruise()
    assert c.phraseology(a) == "VIPER E, DESCEND AND MAINTAIN 12,000 FT, RESUME NORMAL SPEED"
    assert isinstance(c.commands(a, "WAO1")[-1], ResumeCruiseCommand)
    c.bind(aircraft())          # another aircraft: pending clearance dropped
    assert not c.pending
    assert fmt_level(14000) == "FL140" and fmt_level(9500) == "9,500 FT"


def test_pick_heading_and_kt1_uses_knots() -> None:
    a = aircraft(heading=0.0)
    c = ClearanceComposer()
    c.bind(a)
    c.pick(a, 36.7, 127.4)            # due east
    assert c.heading == 90.0 and not c.picking
    k = aircraft(kind="KT1")
    c.bind(k)
    assert c.unit == "KT"
    c.nudge_speed(k, 1)
    assert c.speed_kt is not None and c.mach is None
