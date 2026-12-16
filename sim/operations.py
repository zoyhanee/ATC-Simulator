"""
The simulator's part of the MCRC operations (phase 0-6c3a,
docs/architecture/21_phase0_engine_split.md section 16.3).

`operations.Operations` is the operational core: flight plans, hand-off,
MOA board, CDCM, identities, flight data. What plays the world around
the trainee is here, on the simulator side:

* the simulated counterpart positions (sim.positions: departure control,
  weapons controllers, the other WAOs and approach on a transit chain);
* the scripted traffic (sim.traffic: the day's sorties, civil flights);
* separation-training encounters (sim.encounters) and real ADS-B
  traffic (sim.live_traffic), when the scenario has them;
* the simulator's own copy of the plan (sim.exercise_script) and the
  core's state as the simulator may read it (sim.core_view.CoreView).

They reach the core only by messages: Coordination (`coordination`,
below) and events (`emit`), both through the simulator's outbox
(sim.outbox: with their place in the tick, phase 0-6c3b2), filed flight
plans (also through the outbox, topics.FLIGHT_PLAN_FILED, phase 0-6c3c3b)
and ADS-B reports (topics.ADSB). The coordinator
(runtime.simulation_engine) runs the simulator's steps of a tick between
the core's steps, in the order of 16.2; after each of them the core
takes that step's coordination, events and plans, so the order of state
changes and events is the one it had while both were one object.

What it knows of the session is static or the simulator's own: the
airspace, the operations config, the trainee position, the seed (flight
ids), the clock of the tick.
"""

from __future__ import annotations

from uuid import UUID

from bus import v1
from operations.airspace import MOA
from operations.operations import OperationsConfig, planned_flight_id
from runtime.sim_event import SimEvent
from sim.core_view import CoreView
from sim.exercise_script import ExerciseScript
from sim.outbox import SimOutbox
from sim.positions import SimulatedPositions
from sim.traffic import SimulatedTraffic


class CoordinationSender:
    """
    The simulator's side of the coordination link: Coordination messages
    stamped with the tick, sent through the outbox (their place in the
    tick). The core applies them at that place (runtime.simulator_link).
    """

    def __init__(self, operations: SimulatedOperations):
        self.operations = operations

    def send(
        self,
        world,
        kind,
        from_position: str = "",
        to_position: str = "",
        callsign: str = "",
        moa_id: str = "",
        base_id: str = "",
        value: float | None = None,
        value2: float | None = None,
        text: str = "",
        cleared=None,
        origin=v1.Origin.ORIGIN_SIM,
    ) -> None:
        """Send a coordination message (operations.coordination describes the fields)."""
        ops = self.operations
        ops.outbox.coordinate(v1.Coordination(
            stamp=v1.Stamp(tick=ops.tick, time_s=ops.now), kind=kind, origin=origin,
            from_position=from_position or "", to_position=to_position or "", callsign=callsign or "",
            moa_id=moa_id or "", base_id=base_id or "", ssr_code=None, value=value, value2=value2, text=text or "",
            cleared=cleared, order=None,
        ))


class SimulatedOperations:
    def __init__(
        self,
        core,
        outbox: SimOutbox,
        live_traffic=None,
        encounters=None,
    ) -> None:
        """
        `core`: the session's operations.Operations, at the start of the
        session - its plan (copied into the exercise script) and static
        data; afterwards the simulator reads it only through `self.core`.
        `outbox`: the simulator's (sim.engine.SimulatorEngine.outbox).
        """

        self.airspace = core.airspace
        self.config: OperationsConfig = core.config
        self.trainee_position: str = core.trainee_position
        self.seed = core.seed
        self.now = 0.0
        self.tick = 0
        self.bus = None
        self.outbox = outbox
        # the core's state, as the simulator may read it (T20; a copy since 0-6c2)
        self.core = CoreView.of(core)
        self.coordination = CoordinationSender(self)
        # the simulator's own copy of the plan (T12, phase 0-6b3c)
        self.script = ExerciseScript(core.sorties.values(), core.civil_flights, core.delays)
        self.positions = SimulatedPositions(self, self.script)
        self.traffic = SimulatedTraffic(self, self.script)
        # sim.encounters.EncounterInjector (separation training), optional
        self.encounters = encounters
        # sim.live_traffic.LiveTrafficManager (real civil ADS-B traffic), optional
        self.live_traffic = live_traffic
        self._moa_by_controller = {moa.controller_position: moa for moa in self.airspace.moas.values()}

    # ------------------------------------------------------------------
    # Lookups (static data)
    # ------------------------------------------------------------------

    def aircraft_id_for(self, callsign: str) -> UUID:
        """The flight id of a planned callsign (the same as the core's: from the seed)."""
        return planned_flight_id(self.seed, callsign)

    def moa_for_controller(self, position: str) -> MOA | None:
        return self._moa_by_controller.get(position)

    def emit(self, kind: str, source: str | None = None, **data) -> None:
        """An event of the simulated traffic, for the core to number."""
        self.outbox.emit(SimEvent(tick=self.tick, kind=kind, sim_time=self.now, source=source, data=data,
                                  origin="sim"))

    # ------------------------------------------------------------------
    # Bus
    # ------------------------------------------------------------------

    def attach_bus(self, bus) -> None:
        """
        Filed plans and ADS-B reports go on the engine's bus (coordination
        and events through the outbox); the script reads the filed plans.
        """
        self.bus = bus
        self.script.attach(bus)

    def close_readers(self) -> None:
        """The session ended on a bus that outlives it: stop reading its messages."""
        self.script.detach()

    # ------------------------------------------------------------------
    # The simulator's steps of a tick (the coordinator calls them in order)
    # ------------------------------------------------------------------

    def initialize(self, world) -> None:
        """
        Sorties of other units already working in a MOA at the start (after
        the core's reservations; sent between ticks).
        """
        self.traffic.initial_occupants(world)

    def begin_tick(self, now: float, tick: int) -> None:
        """The tick's clock (the core's state of this point came just before: SimulatorEngine.take_core_state)."""
        self.now = now
        self.tick = tick

    def launch_sorties(self, world) -> None:
        """Late MOA occupants, sorties at their take-off time, the other WAOs' CDCM of their sorties."""
        with self.outbox.step(v1.SimStep.SS_LAUNCH):
            self.traffic.place_late_occupants(world)
            self.traffic.spawn_sorties(world)
            self.positions.cdcm_of_other_waos(world)

    def fly_transits(self, world) -> None:
        """Transit flights along their hand-off chain; encounters planned against the trainee's sorties."""
        with self.outbox.step(v1.SimStep.SS_TRANSITS):
            self.positions.transit_traffic(world)
            if self.encounters is not None:
                self.encounters.update(world, self)

    def start_civil(self, world) -> None:
        """Scheduled and filed civil flights at their time; the real ADS-B traffic."""
        with self.outbox.step(v1.SimStep.SS_CIVIL):
            self.traffic.spawn_civil(world)
            if self.live_traffic is not None:
                self.live_traffic.update(world, self)

    def report(self, world) -> None:
        """MOA delays, overruns, weapons controllers taking aircraft, mission and civil flight ends."""
        with self.outbox.step(v1.SimStep.SS_REPORT):
            self.positions.report_delays(world)
            self.positions.report_overruns(world)
            self.positions.weapons_controllers(world)
            self.positions.complete_missions(world)
            self.traffic.complete_civil(world)
