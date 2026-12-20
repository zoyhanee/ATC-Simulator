"""
Round-trip check of the generated Python types (atc.idl -> idlc -l py).

    idlc -l py -o <gen> interfaces/atc.idl      # see interfaces/README.md
    python interfaces/check_roundtrip.py <gen>

Builds one sample of every message that carries optionals, unions or
batches, serialises and deserialises it, and compares. Also times a
500-plot PlotBatch (the per-tick volume of the spike).
"""

import json
import sys
import time

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "gen/py")

from atc.v1 import (  # noqa: E402  (generated)
    AltitudeParams, Candidate, ClearedValues, Command, CommandBody, CommandKind, ControlInput, Decision,
    Event, EventCategory, FixRef, FlightKind, FlightStatus, FlightStrip, Category, HeadingParams, HoldParams,
    AerodromeState, MoaState, NavMode, SessionInfo, SystemMode, NoParams, Objective, Origin, PlannedFlight, PlotBatch, ReassignMoaParams, RoutePoint, Stamp,
    StcaAlert, AiNote, InstructorPicture, LiveLevel, SimControl, SimControlKind, SimRunState, SimStatus,
    SimSetup, FlightEnded,
    TruthPair, TruthRoute,
    SetIdentityParams, SystemTrackBatch, TurnDirection, SimOrder, SimStep, CommandProgress, CommandStatus,
    TimeSync, TickPhase, TopicCount, ClockMode, AiSetting, AiNotes,
    CoreSnapshot, CoreStatePoint, HandoffRef, SortieRef, CallsignRef, RunwayRef, CatalogFlight, CatalogLink, StcaPair,
)

S = Stamp(tick=1200, time_s=1200.0)
A = "6f1d2c3b-1a2b-4c5d-8e9f-0a1b2c3d4e5f"
N = 500


def plot_batch(n: int) -> PlotBatch:
    return PlotBatch(
        stamp=S,
        sac=[25] * n, sic=[10 + i % 9 for i in range(n)],
        detect_time_s=[1199.0 + i * 1e-3 for i in range(n)],
        rho_nm=[50.0 + i % 200 for i in range(n)], theta_deg=[(i * 7.3) % 360.0 for i in range(n)],
        lat_deg=[35.0 + (i % 100) * 0.03 for i in range(n)], lon_deg=[127.0 + (i % 100) * 0.03 for i in range(n)],
        mode3a=[0o4000 + i % 512 for i in range(n)], mode_c_ft=[20000 + i * 10 for i in range(n)],
        mode_s=[0x710000 + i for i in range(n)], valid=[7] * n,
        heading_deg=[(i * 3.1) % 360.0 for i in range(n)], ground_speed_kt=[300.0 + i % 200 for i in range(n)],
        vertical_rate_fpm=[0.0 if i % 3 else -1500.0 for i in range(n)],
    )


def samples() -> dict:
    strip = FlightStrip(
        callsign="FALCON A", category=Category.CAT_MILITARY, kind=FlightKind.KIND_MOA, aircraft_type="F-16",
        formation_size=2, base_id="RKTN", status=FlightStatus.FS_WAO, identity="F", ssr_code=0o4021,
        track_number=17, owner="WAO6", offered_to=None, offered_at_s=None, next_position="WC-MOA10",
        nav_mode=NavMode.NAV_HEADING,
        cleared=ClearedValues(heading_deg=270.0, turn_direction=TurnDirection.TURN_LEFT, altitude_ft=25000.0,
                              speed_kt=None, mach=0.85, vertical_speed_fpm=None, cruise_speed=False,
                              direct_to="", holding_fix=""),
        planned_moa="MOA 10", assigned_moa="MOA 10", takeoff_time_s=600.0, airborne_time_s=610.0,
        mission_duration_s=3600.0, eta_moa_entry_s=1500.0, eta_arrival_s=None, destination_base=None,
        origin="", destination="", cdcm_responsible="WAO6", commit_target=None, fuel_minutes=None,
        identity_manual=False,
    )
    decision = Decision(
        decision_id="d1200.1", decision_maker="RuleBasedWAO@WAO6", callsign="FALCON A",
        objective=Objective.OBJ_MOA_REASSIGNMENT, rationale="MOA 1: expected wait 25 min > 10 min",
        observation_id="1200:WAO6",
        candidates=[Candidate(option="HOLD for MOA 1", feasible=True, score=1500.0, note=""),
                    Candidate(option="REASSIGN MOA 19H", feasible=True, score=410.0, note="nearest")],
        selected=["ReassignMOA(moa_id=MOA 19H)"], confidence=0.8, situation_json='{"wait_s": 1500}',
    )
    commands = [
        Command(callsign="FALCON A", body=CommandBody(
            reassign_moa=ReassignMoaParams(moa_id="MOA 19H", reason="DELAY", expected_wait_s=1500.0))),
        Command(callsign="FALCON A", body=CommandBody(
            heading=HeadingParams(heading_deg=120.0, turn_direction=TurnDirection.TURN_RIGHT))),
        Command(callsign="FALCON B", body=CommandBody(altitude=AltitudeParams(altitude_ft=24000.0))),
        Command(callsign="FALCON B", body=CommandBody(hold=HoldParams(
            fix=FixRef(identifier="M1-HL", lat_deg=36.1, lon_deg=127.9, alt_ft=0.0), inbound_course_deg=None, leg_s=60.0,
            right_turns=True, speed_kt=None))),
        Command(callsign="FALCON C", body=CommandBody(
            discriminator=CommandKind.CMD_ACCEPT_HANDOFF, value=NoParams(reserved=0))),
        Command(callsign="KAL123", body=CommandBody(set_identity=SetIdentityParams(code="AUTO"))),
    ]
    return {
        "PlotBatch": plot_batch(N),
        "SystemTrackBatch": SystemTrackBatch(
            stamp=S, track_number=[1, 2], callsign=["FALCON A", ""], mode3a=[0o4021, 0o1200], mode_s=[0, 0x71BE01],
            lat_deg=[36.0, 37.4], lon_deg=[128.0, 126.4], altitude_ft=[25000.0, 35000.0], heading_deg=[270.0, 45.0],
            ground_speed_kt=[480.0, 450.0], vertical_speed_fpm=[0.0, -500.0], source=[0, 1],
            plot_age_s=[1.0, 0.5], sigma_nm=[0.06, 0.0], last_sac=[25, 0], last_sic=[11, 0], coast_s=[36.0, 36.0],
            velocity_known=[True, False]),
        "FlightStrip": strip,
        "PlannedFlight": PlannedFlight(
            callsign="ENC01", category=Category.CAT_CIVIL, kind=FlightKind.KIND_CIVIL, aircraft_type="A320",
            formation_size=1, base_id="", planned_moa="", takeoff_time_s=1200.0, mission_duration_s=0.0,
            destination_base=None, handoff_chain=[], origin="", destination="", ssr_code=None,
            route=[RoutePoint(identifier="ENC01-A", lat_deg=36.0, lon_deg=128.0),
                   RoutePoint(identifier="ENC01-M", lat_deg=36.2, lon_deg=128.3)],
            cruise_altitude_ft=24000.0, cruise_speed_kt=450.0, encounter_for="FALCON A",
            background=False, order=SimOrder(step=SimStep.SS_TRANSITS, seq=3)),
        "SessionInfo": SessionInfo(session_id="WAOTrainingScenario/5", mode=SystemMode.MODE_TRAINING,
                                   trainee_position="WAO6", scenario="WAOTrainingScenario", seed=5,
                                   start_clock_s=32400.0, observation_model="RADAR_NET", schema_version="1",
                                   config_json="{}", has_clock=True, moas=["MOA 10", "MOA 14"], test_areas=["R-26H"],
                                   setup="WAO6", live_civil=True, ai_wao=True, ai_resolve_conflicts=False,
                                   recorded=True, checkpoint_interval_s=300.0, tick_rate_hz=1,
                                   record_json=json.dumps({"name": "session_x", "header": {"seed": 1}})),
        "AerodromeState": AerodromeState(base_id="GANGNEUNG", icao="RKNN", active_runway="", manual=False,
                                         wind_direction_deg=320.0, wind_speed_kt=10.0),
        "MoaState": MoaState(moa_id="MOA 10", active=True, occupant="FALCON A", expected_release_s=None,
                             reserved_by=["EAGLE B"]),
        "StcaAlert": StcaAlert(pair_id="FALCON A|KAL123", first="FALCON A", second="KAL123", first_track=17,
                               second_track=42, time_to_los_s=85.0, cpa_distance_nm=2.1, vertical_at_cpa_ft=300.0,
                               current_distance_nm=14.0, first_alert_s=1190.0, held=False),
        "ControlInput": ControlInput(stamp=S, input_id="hmi-1:42", issuer="WAO6", origin=Origin.ORIGIN_AI,
                                     decision=[decision], commands=commands, agent="RuleBasedWAO",
                                     decision_ref=None),
        "Event": Event(stamp=S, event_id="1200.3", kind="COMMAND_EXECUTED", category=EventCategory.EC_COMMAND,
                       source="WAO6", target="FALCON A", cause="1200.1", data_json='{"command_id": "1200.c1"}',
                       order=None),
        # a simulator event (0-6c3b2): no id, the core numbers it at its place in the tick
        "Event (sim)": Event(stamp=S, event_id="", kind="TURN_STARTED", category=EventCategory.EC_STATE_CHANGE,
                             source="", target="FALCON A", cause="1200.3", data_json='{"from_deg": 90.0}',
                             order=SimOrder(step=SimStep.SS_MOTION, seq=7)),
        "CommandProgress": CommandProgress(stamp=S, command_id="1200.c2", status=CommandStatus.CS_COMPLETED,
                                           order=SimOrder(step=SimStep.SS_MOTION, seq=8)),
        "CoreSnapshot": CoreSnapshot(
            stamp=S, point=CoreStatePoint.CSP_TICK_END, unchanged=False,
            handoff=[HandoffRef(aircraft_id=A, owner="WAO1", offered_to="ACC", offered_at_s=1190.0)],
            moas=[MoaState(moa_id="MOA 10", active=True, occupant="FALCON A", expected_release_s=4800.0,
                           reserved_by=["EAGLE B"])],
            sorties=[SortieRef(callsign="FALCON A", status=FlightStatus.FS_WAO, assigned_moa="MOA 10",
                               release_time_s=4800.0, aircraft_id=A, airborne_time_s=900.0, cdcm_expected="1234",
                               cdcm_code=None)],
            callsigns=[CallsignRef(aircraft_id=A, callsign="FALCON A")], flights=[A],
            runways=[RunwayRef(base_id="GANGNEUNG", active_runway="33")],
            stca=[StcaPair(first=A, second=A.replace("1", "2"), time_to_los_s=95.0)],
            catalog_flights=[CatalogFlight(entity_id="Flight:FALCON A", callsign="FALCON A", kind="MOA",
                                           phase="ENROUTE", aircraft_id=A)],
            catalog_links=[CatalogLink(aircraft_id=A, entity_id="Flight:FALCON A")]),
        "AiSetting": AiSetting(stamp=S, enabled=False),
        "AiNotes": AiNotes(stamp=S, notes=[AiNote(callsign="FALCON A", rationale="MOA 1 busy: holding at HOLD1")]),
        "SimControl": SimControl(request_id="console.7", kind=SimControlKind.SC_SET_WIND, speed=0,
                                 base_id="GANGNEUNG", runway="", wind_direction_deg=330.0, wind_speed_kt=12.0,
                                 enabled=False, traffic="", note_kind="", data_json=""),
        "SimStatus": SimStatus(host="sim", state=SimRunState.SR_PAUSED, speed=4, speed_locked=False,
                               scenario="WAO6", replay=False, traffic="LIVE", ai_available=True, ai_enabled=False,
                               recording=True, scoring=False, live_level=LiveLevel.LIVE_STALE,
                               live_status="ADS-B 41 ac 35s", last_request_id="console.7", last_request_ok=False,
                               last_request_note="base NOWHERE"),
        "SimSetup": SimSetup(host="sim", setup_json='{"scenario": "WAO6"}'),
        "FlightEnded": FlightEnded(callsign="FALCON A", time_s=5400.0),
        "TimeSync": TimeSync(stamp=S, mode=ClockMode.CLOCK_LOCKSTEP, speed=1.0, phase=TickPhase.PHASE_FLIGHT_DONE,
                             sender="sim", sent=[TopicCount(topic="atc_v1_sim_events", count=3)]),
        "TimeSync (between ticks)": TimeSync(stamp=S, mode=ClockMode.CLOCK_LOCKSTEP, speed=1.0,
                                             phase=TickPhase.PHASE_BETWEEN_TAKEN, sender="core",
                                             sent=[TopicCount(topic="atc_v1_core_state", count=1)]),
        "InstructorPicture": InstructorPicture(
            stamp=S, los=[TruthPair(first="FALCON A", second="KAL123")],
            routes=[TruthRoute(callsign="FALCON A", lat_deg=[37.1, 37.4], lon_deg=[128.2, 128.9], holding=True,
                               hold_lat_deg=37.4, hold_lon_deg=128.9)],
            score=None, ai_notes=[AiNote(callsign="FALCON A", rationale="hand-off accepted")]),
    }


def main() -> None:
    failures = 0
    for name, msg in samples().items():
        data = msg.serialize()
        back = type(msg).deserialize(data)
        ok = back == msg
        failures += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {name:18s} {len(data):6d} bytes")
    batch = plot_batch(N)
    t0 = time.perf_counter()
    for _ in range(50):
        buf = batch.serialize()
    enc = (time.perf_counter() - t0) / 50 * 1e6
    t0 = time.perf_counter()
    for _ in range(50):
        PlotBatch.deserialize(buf)
    dec = (time.perf_counter() - t0) / 50 * 1e6
    print(f"PlotBatch {N} plots: encode {enc:.0f} us, decode {dec:.0f} us")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
