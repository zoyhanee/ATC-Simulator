"""
Configurable WAO training session (WAO 1 / 2 / 3 / 5 / 6).

The position decides the bases, the MOA board (WAO_MOA_POOLS) and
the area shown on the scope; the setup screen decides difficulty,
start time and duration (scenario.sortie_plan.WAOSessionConfig); the
confirmed day flight plan of all wings (operations.day_plan) decides
the sorties (own departures and other units in shared MOAs).
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import ClassVar

from knowledge.location import Location
from operations.data.korea_mcrc import TEST_AREAS, WAO_MOA_POOLS, build_airspace, wao_view
from operations.operations import OperationsConfig
from operations.runway import SurfaceWind
from operations.sortie import SortieStatus
from runtime.world import World
from scenario.base_scenario import BaseScenario
from scenario.scenario_result import ScenarioResult
from scenario.session_plan import SessionPlan
from scenario.sortie_generator import generate_day_plan, session_sorties
from scenario.sortie_plan import DIFFICULTIES, WAOSessionConfig
from scenario.traffic_generator import generate_civil

RESERVATION_LEAD_S = 1800.0


def plan_for(cfg: WAOSessionConfig):
    """
    The confirmed day plan of the session, or a generated one
    (difficulty, seed and the per-base daily sorties of the setup).
    """

    if cfg.day_plan is not None:
        return cfg.day_plan
    return generate_day_plan(cfg.difficulty, cfg.seed, cfg.daily_sorties)


@dataclass(slots=True)
class WAOTrainingScenario(BaseScenario):
    config: WAOSessionConfig = field(default_factory=WAOSessionConfig)
    # sim.live_traffic.LiveTrafficManager (real civil traffic)
    live_traffic: object | None = None
    # the civil traffic is live where this copy holds no feed: the core's copy of the
    # scenario, rebuilt from SessionInfo (scenario.session_rebuild, phase 0-6c5o)
    live_civil: bool = False
    grants_authority_on_spawn = False
    _world_time: float = field(default=0.0, init=False)
    # what the trainee / AI perceives (runtime.observation_model)
    observation_model: object | None = field(default=None, init=False)
    # sim.encounters.EncounterInjector of the session (simulator side; set by build_plan)
    encounters: object | None = field(default=None, init=False)
    # the session's plan (initialize), and the simulator's operations built from it (bind_simulator)
    plan: SessionPlan | None = field(default=None, init=False, repr=False, compare=False)
    builds_session_plan: ClassVar[bool] = True
    simulated: object | None = field(default=None, init=False, repr=False, compare=False)

    @property
    def civil_is_live(self) -> bool:
        """Real civil traffic (ADS-B) replaces the generated civil flights."""
        return self.live_traffic is not None or self.live_civil

    @property
    def setup(self) -> str:
        """The session setup's name of the scenario (SessionInfo.setup, phase 0-6c5o)."""
        return self.config.position

    @property
    def position(self) -> str:
        return self.config.position

    @property
    def time_limit_s(self) -> float:
        return self.config.duration_s

    def build_plan(self) -> SessionPlan:
        cfg = self.config
        rng = random.Random(f"{cfg.position}/{cfg.difficulty}/{cfg.seed}")
        airspace = build_airspace(WAO_MOA_POOLS[cfg.position], test_areas=TEST_AREAS.get(cfg.position))
        wao = airspace.wao_positions[cfg.position]
        plan = plan_for(cfg)
        sorties = session_sorties(
            plan, cfg.position, airspace, cfg.start_clock_s, cfg.duration_s,
            DIFFICULTIES[cfg.difficulty].overrun_probability, rng,
        )

        civil = []
        if not self.civil_is_live:
            lat, lon, _w, _h = wao_view(airspace, cfg.position)
            civil = generate_civil(
                airspace.chart, Location(lat, lon),
                DIFFICULTIES[cfg.difficulty].civil_per_hour,
                cfg.duration_s, rng,
            )

        winds = {}
        prevailing = rng.uniform(280.0, 340.0)
        for base_id in airspace.bases:
            winds[base_id] = SurfaceWind(
                (prevailing + rng.uniform(-25.0, 25.0)) % 360.0,
                round(rng.uniform(4.0, 16.0)),
            )

        self.encounters = None
        if cfg.encounters:
            from sim.encounters import EncounterInjector

            self.encounters = EncounterInjector(seed=f"{cfg.position}/{cfg.seed}", **(cfg.encounter_params or {}))
        session_config = cfg.to_record(wao.base_ids, plan)
        if self.encounters is not None:
            session_config["encounter_params"] = self.encounters.params()
        sites = getattr(self.observation_model, "sites", None)
        if sites:
            # recorded with the session: a replay sees the same radars
            session_config["radar_sites"] = [site.to_record() for site in sites]
        return SessionPlan(
            airspace=airspace,
            trainee_position=cfg.position,
            sorties=tuple(sorties),
            civil_flights=tuple(civil),
            seed=cfg.seed,
            config=OperationsConfig(reservation_lead_s=RESERVATION_LEAD_S),
            winds=winds,
            clock_offset_s=cfg.start_clock_s,
            session_config=session_config,
            day_plan=plan,
        )

    # ------------------------------------------------------------------

    def initialize(self, world: World) -> None:
        if self.live_traffic is not None:
            self.live_traffic.reset()
        from runtime.observation_model import make_observation_model

        self.observation_model = make_observation_model(
            self.config.observation, seed=self.config.seed, radar_sites=self.config.radar_sites,
        )
        # the session's plan: the simulator builds its operations from it
        # (sim.engine.SimulatorEngine.bind_operations, phase 0-6c4a); the core from the same
        # plan rebuilt from the SessionInfo it announces (scenario.session_rebuild, phase 0-6c5o)
        self.plan = self.build_plan()

    def update(self, world: World, simulation_time: float) -> None:
        self._world_time = simulation_time

    def bind_simulator(self, operations) -> None:
        self.simulated = operations

    def reset(self, world: World) -> None:
        self._world_time = 0.0
        self.simulated = None

    def completed(self, world: World) -> bool:
        if self.simulated is None:
            return False
        return self._world_time >= self.config.duration_s

    def result(self, world: World) -> ScenarioResult:
        simulated = self.simulated
        if simulated is None:
            return ScenarioResult(completed=False, success=False, reason="not loaded")
        completed = self.completed(world)
        # the sorties' phase as the simulator's copy of the core's state shows it (phase 0-6c4a)
        status = simulated.core.sortie_status
        mine = [
            s for s in simulated.script.sorties.values()
            if simulated.is_trainee_sortie(s) and s.takeoff_time <= self._world_time
        ]
        done = (SortieStatus.WEAPONS_CONTROL, SortieStatus.COMPLETE, SortieStatus.HANDED_OFF)
        handed = sum(1 for s in mine if status(s.callsign) in done)
        # airborne for more than 30 min without reaching weapons control
        overdue = sum(
            1 for s in mine
            if status(s.callsign) not in done
            and self._world_time - s.takeoff_time > (3600.0 if s.kind == "TRANSIT" else 1800.0)
        )
        return ScenarioResult(
            completed=completed,
            success=completed and overdue == 0,
            reason=f"{handed}/{len(mine)} airborne sorties handed to weapons control, {overdue} overdue",
        )
