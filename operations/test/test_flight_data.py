"""
Flight data as messages (phase 0-2 slice C3): FlightStrip / MoaState
published by the core, and the data blocks built from them.
"""

from bus import Disposed, topics
from controller.rule_based_wao import RuleBasedWAO
from operations.flight_data import strip_fields, strip_for
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.wao_scenario import WAOScenario


def _direct_fields(ops, aircraft) -> dict:
    """The data-block fields as Operations.track_info read them before slice C3."""
    sortie = ops.sortie_for(aircraft.id)
    return {
        "owner": ops.handoff.owner(aircraft.id),
        "offered_to": ops.handoff.offered_to(aircraft.id),
        "offered_at": ops.handoff.offered_at(aircraft.id),
        "identity": ops.identity_of(aircraft.id),
        "commit_target": ops.callsign_for(ops.commits[aircraft.id]) if aircraft.id in ops.commits else None,
        "planned_moa": sortie.planned_moa if sortie else None,
        "assigned_moa": sortie.assigned_moa if sortie else None,
        "sortie_status": sortie.status.value if sortie else None,
        "base_id": sortie.base_id if sortie else None,
        "sortie_kind": sortie.kind if sortie else None,
        "destination_base": sortie.destination_base if sortie else None,
        "next_position": ops.next_position(aircraft.id) if sortie else None,
        "mission_duration_s": sortie.mission_duration_s if sortie else None,
        "cdcm_responsible": ops.cdcm_responsible(sortie) if sortie else None,
    }


def test_strips_and_board_on_the_bus_follow_the_core_state() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    ops = engine.world.operations
    engine.set_controllers([RuleBasedWAO(ops.airspace, "WAO1")])
    strips_reader = engine.bus.reader(topics.FLIGHT_STRIPS)
    board_reader = engine.bus.reader(topics.MOA_BOARD)
    strips, board, kinds = {}, {}, set()
    checked = disposed = 0
    while not engine.is_finished():
        engine.tick()
        # every message went through CDR (InProcessBus round trip): the contract holds the values;
        # the strip of a flight the core no longer manages is disposed (phase 0-4)
        for m in strips_reader.take():
            if isinstance(m, Disposed):
                strips.pop(m.message.callsign)
                disposed += 1
            else:
                strips[m.callsign] = m
                kinds.add(m.kind.name)
        board.update((m.moa_id, m) for m in board_reader.take())
        if engine.clock.tick % 60:
            continue
        for moa_id in ops.board.moa_ids():
            status = ops.board.status(moa_id)
            state = board[moa_id]
            assert (state.active, state.occupant, state.expected_release_s, list(state.reserved_by)) == (
                status.active, status.occupant, status.expected_release_time, status.reserved_by)
        managed = {flight for flight in ops.handoff.owners() if not ops.flight_ended(flight)}
        assert set(strips) == {ops.callsign_for(flight) for flight in managed}
        for aircraft in engine.world.aircraft():
            if aircraft.id not in managed:
                continue
            received = strips[ops.callsign_for(aircraft.id)]
            assert strip_fields(received) == _direct_fields(ops, aircraft)
            checked += 1
    assert checked > 100
    assert kinds >= {"KIND_MOA", "KIND_CIVIL"}
    assert disposed > 0


def test_track_info_takes_the_core_fields_from_the_strip() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    ops = engine.world.operations
    seen = 0
    for _ in range(900):
        engine.tick()
        for aircraft in engine.world.aircraft():
            info = ops.track_info(aircraft)
            for name, value in _direct_fields(ops, aircraft).items():
                assert getattr(info, name) == value, name
            seen += 1
    assert seen > 0


def test_unchanged_strips_are_not_published_again() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    ops = engine.world.operations
    for _ in range(30):
        engine.tick()
    before = ops.flight_data.published
    ops.publish_flight_data(engine.world)
    assert ops.flight_data.published == before
    aircraft = next(iter(engine.world.aircraft()))
    assert strip_for(ops, aircraft.id).callsign == ops.callsign_for(aircraft.id)
