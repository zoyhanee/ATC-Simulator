from knowledge.aircraft import Aircraft
from knowledge.flight_rules import FlightRules
from knowledge.flight_plan import FlightPlan
from knowledge.location import Location
from knowledge.aircraft_state import AircraftState


def test_create_aircraft() -> None:
    aircraft = Aircraft()

    assert aircraft.callsign == ""
    assert aircraft.state.location.latitude == 0.0
    assert aircraft.state.location.longitude == 0.0
    assert aircraft.state.location.altitude == 0.0
    assert aircraft.state.heading == 0.0
    assert aircraft.state.ground_speed == 0.0
    assert aircraft.state.vertical_speed == 0.0


def test_aircraft_name() -> None:
    aircraft = Aircraft(
        name="Aircraft",
        callsign="KAL123",
    )

    assert aircraft.name == "Aircraft"
    assert aircraft.callsign == "KAL123"


def test_aircraft_position() -> None:
    aircraft = Aircraft(
        state=AircraftState(
            location=Location(
                latitude=37.460,
                longitude=126.440,
            ),
        ),
    )

    assert aircraft.state.location.latitude == 37.460
    assert aircraft.state.location.longitude == 126.440


def test_aircraft_motion_state() -> None:
    aircraft = Aircraft(
        state=AircraftState(
            location=Location(
                latitude=37.460,
                longitude=126.440,
                altitude=12000,
            ),
            heading=270,
            ground_speed=420,
            vertical_speed=1500,
        ),
    )

    assert aircraft.state.location.altitude == 12000
    assert aircraft.state.heading == 270
    assert aircraft.state.ground_speed == 420
    assert aircraft.state.vertical_speed == 1500
    

def test_default_flight_plan() -> None:
    aircraft = Aircraft()

    assert aircraft.flight_plan is None


def test_set_flight_plan() -> None:
    aircraft = Aircraft()

    plan = FlightPlan(
        departure="RKSI",
        destination="RKPK",
    )

    aircraft.flight_plan = plan

    assert aircraft.flight_plan is plan


def test_default_flight_rules() -> None:
    aircraft = Aircraft()

    assert aircraft.flight_rules is FlightRules.IFR


def test_set_vfr_rules() -> None:
    aircraft = Aircraft(
        flight_rules=FlightRules.VFR,
    )

    assert aircraft.flight_rules is FlightRules.VFR