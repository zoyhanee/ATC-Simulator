"""
Clearance composer: pending heading / altitude / speed, R/T text,
commands.
"""

from uuid import uuid4

from bus import v1
from knowledge.aircraft import Aircraft
from knowledge.aircraft_category import AircraftCategory
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from ui.clearance import ClearanceComposer, fmt_level

K = v1.CommandKind


def aircraft(heading=180.0, altitude=14000.0, kind="KF16", callsign="VIPER E"):
    return Aircraft(
        id=uuid4(), callsign=callsign, aircraft_type=kind, category=AircraftCategory.MILITARY,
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
    commands = c.commands(a)
    assert [x.body.discriminator for x in commands] == [K.CMD_HEADING, K.CMD_ALTITUDE, K.CMD_SPEED]
    assert {x.callsign for x in commands} == {"VIPER E"}
    assert commands[0].body.value.turn_direction == v1.TurnDirection.TURN_LEFT
    assert commands[1].body.value.altitude_ft == 24000.0 and commands[2].body.value.mach is not None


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
    assert c.commands(a)[-1].body.discriminator == K.CMD_RESUME_CRUISE
    c.bind(aircraft(callsign="VIPER F"))          # another flight: pending clearance dropped
    assert not c.pending
    assert fmt_level(14000) == "FL140" and fmt_level(9500) == "9,500 FT"


def test_pick_heading_and_kt1_uses_knots() -> None:
    a = aircraft(heading=0.0)
    c = ClearanceComposer()
    c.bind(a)
    c.pick(a, 36.7, 127.4)            # due east
    assert c.heading == 90.0 and not c.picking
    k = aircraft(kind="KT1", callsign="BLUE A")
    c.bind(k)
    assert c.unit == "KT"
    c.nudge_speed(k, 1)
    assert c.speed_kt is not None and c.mach is None
