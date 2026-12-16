"""
Phase 0-3e: the core keeps its ADS-B flights from AdsbBatch messages
only (operations.adsb, T14), and observes the radar track of an ADS-B
aircraft as that flight by its Mode S address, not through the
simulated aircraft (T1).
"""

from uuid import uuid4

import pytest

from bus import topics, v1
from knowledge.aircraft_performance import get_performance
from knowledge.location import Location
from operations.adiz import civil_identity_at
from operations.adsb import flight_id
from runtime.observation_model import RadarNetworkObservationModel
from runtime.simulation_engine import SimulationEngine
from runtime.test.test_radar_network import SITE_A, state
from runtime.world import World
from scenario.wao_scenario import WAOScenario
from traffic.reports import address_of_hex, hex_of_address

KADIZ = (36.5, 127.5)        # inside the KADIZ only


@pytest.fixture()
def ops():
    engine = SimulationEngine(world=World(), scenario=WAOScenario())
    engine.tick()
    return engine.world.operations, engine.world


def report(ops, world, hex_id="71c011", callsign="KAL1201", at=KADIZ, registration="HL8011", age=0.0):
    now = ops.now
    ops.coordination.bus.publish(topics.ADSB, v1.AdsbBatch(
        stamp=v1.Stamp(tick=ops.tick, time_s=now), address=[address_of_hex(hex_id)], callsign=[callsign],
        report_time_s=[now - age], lat_deg=[at[0]], lon_deg=[at[1]], baro_alt_ft=[35000],
        ground_speed_kt=[450.0], track_deg=[90.0], vertical_rate_fpm=[0.0], aircraft_type=["B77W"],
        registration=[registration],
    ))
    ops.adsb.update(world)


def test_a_new_address_is_an_acc_flight_with_callsign_and_adiz_identity(ops) -> None:
    ops, world = ops
    report(ops, world)
    flight = flight_id("71c011")
    assert world.get_entity(flight) is None                  # no simulated aircraft: messages only
    assert ops.adsb.flight_of(address_of_hex("71c011")) == flight
    assert ops.handoff.owner(flight) == "ACC"
    assert ops.callsign_for(flight) == "KAL1201"
    assert ops.identity_of(flight) == "F"                    # KADIZ
    assert flight not in ops.manual_identities


def test_a_flight_without_a_callsign_takes_its_registration_then_its_reported_callsign(ops) -> None:
    ops, world = ops
    report(ops, world, callsign="", registration="HL8022", hex_id="71c022")
    flight = flight_id("71c022")
    assert ops.callsign_for(flight) == "HL8022"
    report(ops, world, callsign="AAR8945", registration="HL8022", hex_id="71c022")
    assert ops.callsign_for(flight) == "AAR8945"
    report(ops, world, callsign="", registration="", hex_id="71c033")
    assert ops.callsign_for(flight_id("71c033")) == "71C033"


def test_the_reported_position_is_extrapolated_to_now_for_the_identity(ops) -> None:
    ops, world = ops
    kadiz = next(z for z in ops.adiz_zones if z.country == "KR")
    lon = 125.0
    while kadiz.contains(37.0, lon):     # just west of the KADIZ at 37 N
        lon -= 0.01
    assert civil_identity_at(ops.adiz_zones, Location(37.0, lon), "a1b2c3", "UAL892") != "F"
    # reported 40 s ago there, flying east at 450 kt: 5 NM on, inside the KADIZ now
    report(ops, world, hex_id="a1b2c3", callsign="UAL892", at=(37.0, lon), age=40.0)
    assert ops.identity_of(flight_id("a1b2c3")) == "F"


def test_a_flight_without_reports_for_the_max_age_ends(ops) -> None:
    ops, world = ops
    report(ops, world)
    flight = flight_id("71c011")
    ops.now += ops.adsb.max_age_s
    ops.adsb.update(world)
    assert ops.handoff.owner(flight) == "ACC"                # not yet: exactly max_age_s
    ops.now += 1.0
    ops.adsb.update(world)
    assert ops.adsb.flight_of(address_of_hex("71c011")) is None
    assert ops.handoff.owner(flight) is None
    report(ops, world)                                       # it comes back: the same flight id
    assert ops.adsb.flight_of(address_of_hex("71c011")) == flight


def test_a_callsign_back_on_another_aircraft_names_the_one_flying(ops) -> None:
    """Phase 0-6b1: a command's callsign is resolved by the core; an ended flight that used it does not win."""
    ops, world = ops
    report(ops, world, hex_id="71c011", callsign="KAL123")
    ops.now += ops.adsb.max_age_s + 1.0
    ops.adsb.update(world)                                   # the first one ends
    assert not ops.flight_known(flight_id("71c011"))
    report(ops, world, hex_id="71c044", callsign="KAL123")   # the callsign comes back on another aircraft
    assert ops.flight_known(flight_id("71c044"))
    assert ops.flight_id_of("KAL123") == flight_id("71c044")


def test_non_icao_addresses_round_trip() -> None:
    for hex_id in ("71c011", "000001", "~1a2b3c"):
        assert hex_of_address(address_of_hex(hex_id)) == hex_id
    assert address_of_hex("~000001") != address_of_hex("000001")


def _observed(adsb_flights: dict, address):
    model = RadarNetworkObservationModel(sites=(SITE_A,), seed=1)
    model.set_flight_data({}, lambda callsign: None, None, None, adsb_flights.get)
    aircraft = uuid4()
    model.set_transponders(lambda aircraft_id: None, lambda aircraft_id: address)
    seen = {}
    for t in range(13):
        seen, _quality = model.observe({aircraft: state()}, float(t))
    return model, aircraft, seen


def test_the_radar_track_of_an_adsb_aircraft_is_its_adsb_flight() -> None:
    address = address_of_hex("71c011")
    flight = flight_id("71c011")
    model, aircraft, seen = _observed({address: flight}, address)
    assert list(seen) == [flight]                            # by the Mode S address, not the aircraft (T1)
    assert aircraft not in seen and model.uncorrelated > 0


def test_a_track_with_neither_a_plan_nor_an_adsb_identity_is_not_observed() -> None:
    model, _aircraft, seen = _observed({}, None)
    assert seen == {} and model.unidentified > 0


def test_the_simulator_and_the_core_give_an_adsb_flight_one_id() -> None:
    from sim.live_traffic import LiveTrafficManager

    assert flight_id("71C011") == flight_id("71c011") == LiveTrafficManager.aircraft_id("71c011")
    assert flight_id("~1A2B3C") == LiveTrafficManager.aircraft_id("~1a2b3c")


def test_simulated_addresses_never_collide_with_a_reported_address() -> None:
    from sim.radar_plots import SIM_ADDRESS_BASE

    assert SIM_ADDRESS_BASE > address_of_hex("ffffff") and SIM_ADDRESS_BASE > address_of_hex("~ffffff")


class _Routes:
    """A route lookup that knows one callsign (traffic.routes.RouteLookup's get / request)."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def get(self, callsign):
        from traffic.routes import RouteInfo

        return RouteInfo(origin="RKSI", destination="KLAX", plausible=True) if callsign == "KAL017" else None

    def request(self, callsign, latitude, longitude) -> None:
        self.asked.append(callsign)


def test_the_data_block_of_an_adsb_flight_comes_from_its_messages(ops) -> None:
    ops, world = ops
    ops.adsb.routes = routes = _Routes()
    report(ops, world, hex_id="71c017", callsign="KAL017", age=2.0)
    report(ops, world, hex_id="71c018", callsign="KAL018")
    info = ops.track_info(flight_id("71c017"))
    assert (info.callsign, info.category, info.aircraft_type, info.nav_mode) == ("KAL017", "CIVIL", "B77W", "HEADING")
    assert (info.origin, info.destination) == ("RKSI", "KLAX")
    assert (info.track_source, info.adsb_hex, info.owner, info.identity) == ("ADSB", "71c017", "ACC", "F")
    assert info.report_time == round(ops.now - 2.0, 3) and info.fuel_minutes is None
    assert ops.track_info(flight_id("71c018")).origin is None and routes.asked == ["KAL018"]
    assert ops.track_info(uuid4()) is None                   # a flight the core does not know


def test_commands_to_an_adsb_flight_are_checked_against_the_feed_type(ops) -> None:
    ops, world = ops
    report(ops, world, hex_id="71c019", callsign="KAL019")
    view = ops.flight_view(flight_id("71c019"))
    assert view.performance is get_performance("B77W") and not view.has_route


def test_the_system_track_of_an_adsb_flight_carries_its_callsign() -> None:
    # phase 0-4b: a console finds the flight's strip by the track's callsign
    from bus import InProcessBus

    address = address_of_hex("71c011")
    flight = flight_id("71c011")
    bus = InProcessBus()
    model = RadarNetworkObservationModel(sites=(SITE_A,), seed=1)
    model.attach_bus(bus)
    reader = bus.reader(topics.SYSTEM_TRACKS)
    model.set_flight_data({}, lambda callsign: None, None, None, {address: flight}.get,
                          {flight: "KAL1201"}.get)
    model.set_transponders(lambda aircraft_id: None, lambda aircraft_id: address)
    aircraft = uuid4()
    for t in range(13):
        model.observe({aircraft: state()}, float(t))
    batch = reader.take()[-1]
    assert list(batch.callsign) == ["KAL1201"] and list(batch.mode_s) == [address]
    track = next(iter(model.tracker.tracks.values()))
    assert track.callsign == ""                       # still uncorrelated (no plan): only the message names it
