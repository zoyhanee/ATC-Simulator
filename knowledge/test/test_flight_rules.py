from knowledge.flight_rules import FlightRules


def test_ifr_rule() -> None:
    assert FlightRules.IFR.value == "IFR"


def test_vfr_rule() -> None:
    assert FlightRules.VFR.value == "VFR"