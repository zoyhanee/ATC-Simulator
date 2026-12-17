"""
The plan of a session (phase 0-6c4a, docs/architecture/21_phase0_engine_split.md
section 16.3): what the scenario decides before the session starts, from its
settings and seed alone.

Both sides are built from it: the operational core (operations.Operations,
`Operations.from_plan`) keeps its flight plans and changes them as the session
runs; the simulator (sim.operations.SimulatedOperations) keeps its own copy of
what it flies (sim.exercise_script) and reads the core's state only from the
core's messages (sim.core_view). Neither is built from the other, so the two can
run in separate processes that each build the same plan from the same settings.
What the simulator takes from the scenario object besides the plan (its real
ADS-B traffic and its encounter injector, which `build_plan` sets up) is its
own; the core takes the ADS-B route database from it as well until phase 0-6c4
moves that.

The plan is not changed once built; the core takes copies of its sorties,
civil flights, delays, settings and session config. The core's plan is its own
build from the session's SessionInfo (scenario.session_rebuild, phase 0-6c5o),
which sets the received day plan source before anything reads the plan.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from operations.operations import OperationsConfig


@dataclass(frozen=True, slots=True)
class SessionPlan:
    """
    airspace          the static airspace (operations.airspace.Airspace)
    trainee_position  the WAO position the trainee (or AI) plays
    sorties           the day's sorties (operations.sortie.Sortie, as planned)
    civil_flights     the scheduled civil flights (operations.operations.CivilFlight)
    delays            the scripted MOA delays (operations.operations.DelayInjection)
    seed              the session's seed (flight ids: operations.operations.planned_flight_id)
    config            the operations settings (operations.operations.OperationsConfig)
    winds             the bases' surface winds at the start (base id -> SurfaceWind)
    clock_offset_s    local time of day at T+0 (None: a scenario without a clock)
    session_config    the setup's settings, recorded with the session (a replay rebuilds it)
    day_plan          the confirmed day flight plan of all wings (operations.day_plan), if any
    """

    airspace: Any
    trainee_position: str
    sorties: tuple = ()
    civil_flights: tuple = ()
    delays: tuple = ()
    seed: int = 0
    config: OperationsConfig = field(default_factory=OperationsConfig)
    winds: dict = field(default_factory=dict)
    clock_offset_s: float | None = None
    session_config: dict | None = None
    day_plan: Any = None

    def __post_init__(self) -> None:
        # the core keeps its sorties by callsign, the simulator's script lists them: one each
        callsigns = [sortie.callsign for sortie in self.sorties]
        if len(set(callsigns)) != len(callsigns):
            raise ValueError("a session plan names a sortie callsign twice")
