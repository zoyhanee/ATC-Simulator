from knowledge.flight_plan import FlightPlan
from knowledge.flight_rules import FlightRules


def test_create_ifr_flight_plan() -> None:
    plan = FlightPlan(
        departure="RKSI",
        destination="RKPK",
    )

    assert plan.departure == "RKSI"
    assert plan.destination == "RKPK"
    assert plan.flight_rules is FlightRules.IFR


def test_create_vfr_flight_plan() -> None:
    plan = FlightPlan(
        departure="RKSI",
        destination="RKSS",
        flight_rules=FlightRules.VFR,
    )

    assert plan.flight_rules is FlightRules.VFR