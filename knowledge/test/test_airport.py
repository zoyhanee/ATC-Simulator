from knowledge.airport import Airport
from knowledge.location import Location


def test_create_airport() -> None:
    airport = Airport(
        name="Incheon International Airport",
        icao="RKSI",
    )

    assert airport.icao == "RKSI"
    assert airport.iata is None


def test_airport_location() -> None:
    airport = Airport(
        name="Incheon International Airport",
        icao="RKSI",
        location=Location(
            latitude=37.4602,
            longitude=126.4407,
        ),
    )

    assert airport.location.latitude == 37.4602
    assert airport.location.longitude == 126.4407


def test_airport_iata() -> None:
    airport = Airport(
        name="Incheon International Airport",
        icao="RKSI",
        iata="ICN",
    )

    assert airport.iata == "ICN"