from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import ClassVar

from knowledge.location import Location
from knowledge.waypoint import Waypoint
from operations.data.korea_mcrc import build_airspace
from operations.runway import SurfaceWind
from operations.operations import CivilFlight, DelayInjection
from operations.sortie import Sortie, SortieStatus
from runtime.world import World
from scenario.base_scenario import BaseScenario
from scenario.scenario_result import ScenarioResult
from scenario.session_plan import SessionPlan


def route_waypoints(chart, route_id: str, start: str, end: str) -> list[Waypoint]:
    """
    Waypoints of a published ATS route between two points (either
    direction).
    """

    route = chart.route(route_id)
    if route is None:
        raise ValueError(f"Unknown route {route_id}")
    points = route.segments[0]
    ids = [p.identifier for p in points]
    i, j = ids.index(start), ids.index(end)
    selected = points[i:j + 1] if i <= j else list(reversed(points[j:i + 1]))
    return [
        Waypoint(identifier=p.identifier, location=Location(p.latitude, p.longitude))
        for p in selected
    ]


# MOAs (eAIP ENR 5.2) the WAO1 board works with in this scenario
WAO1_MOAS = [
    "MOA 1", "MOA 88", "MOA 80", "MOA 16", "MOA 17", "MOA 18", "MOA 19H", "MOA 2H",
]


@dataclass(slots=True)
class WAOScenario(BaseScenario):
    """
    WAO 1 (서북부: 서산 / 수원) transit-control training scenario on
    the published Korean airspace (eAIP MOAs, TCAs, ATS routes).

    Situations exercised
    --------------------
    * EAGLE11 : planned MOA occupied, short delay -> hold, then enter
    * FALCON01: planned MOA delayed > 10 min -> reassign to the
                nearest available MOA
    * SABER21 : nominal transit and hand-off
    * TIGER31 : late sortie, hold for the delayed occupant
    * Civil traffic on Y711 / Y722 / B576 / G597 crossing the
      fighters' transit
    * Surface wind per base -> active runway -> TCA exit hand-off

    The `seed` jitters take-off times, delay amounts and winds.
    """

    position: str = "WAO1"
    seed: int = 7
    time_limit_s: float = 3600.0
    # sim.live_traffic.LiveTrafficManager: real civil ADS-B
    # traffic replaces the scripted civil flights when given.
    live_traffic: object | None = None
    # the civil traffic is live where this copy holds no feed: the core's copy of the
    # scenario, rebuilt from SessionInfo (scenario.session_rebuild, phase 0-6c5o)
    live_civil: bool = False
    # site records of a recorded session (None: the default list); the trainee sees the
    # radar network's picture (RADAR_NET, phase 0-6b4b: the IDEAL default is retired)
    radar_sites: list | None = None
    observation_model: object | None = field(default=None, init=False)
    # sim.encounters.EncounterInjector of the session (simulator side; set by DrillScenario.build_plan, None here)
    encounters: object | None = field(default=None, init=False)
    # the session's plan (initialize), and the simulator's operations built from it (bind_simulator)
    plan: SessionPlan | None = field(default=None, init=False, repr=False, compare=False)
    builds_session_plan: ClassVar[bool] = True
    simulated: object | None = field(default=None, init=False, repr=False, compare=False)
    grants_authority_on_spawn = False
    _world_time: float = field(default=0.0, init=False)

    @property
    def civil_is_live(self) -> bool:
        """Real civil traffic (ADS-B) replaces the scripted civil flights."""
        return self.live_traffic is not None or self.live_civil

    @property
    def setup(self) -> str:
        """The session setup's name of the scenario (SessionInfo.setup, phase 0-6c5o)."""
        return "WAO1-SCRIPT"

    def build_plan(self) -> SessionPlan:
        rng = random.Random(self.seed)
        jitter = lambda spread: rng.uniform(-spread, spread)  # noqa: E731

        airspace = build_airspace(WAO1_MOAS)
        chart = airspace.chart

        sorties = [
            # Background occupants already working in their MOA
            Sortie(
                callsign="VIPER11", base_id="SEOSAN", aircraft_type="KF16",
                formation_size=2, planned_moa="MOA 1", takeoff_time=-1800.0,
                mission_duration_s=2700.0, initial_moa_occupant=True,
                occupant_release_time=650.0,
            ),
            Sortie(
                callsign="COBRA21", base_id="SUWON", aircraft_type="F5E",
                formation_size=2, planned_moa="MOA 88", takeoff_time=-1800.0,
                mission_duration_s=2700.0, initial_moa_occupant=True,
                occupant_release_time=700.0,
            ),
            # WAO1 sorties
            Sortie(
                callsign="FALCON01", base_id="SUWON", aircraft_type="F5E",
                formation_size=2, planned_moa="MOA 1",
                takeoff_time=120.0 + jitter(20), mission_duration_s=2700.0,
            ),
            Sortie(
                callsign="EAGLE11", base_id="SEOSAN", aircraft_type="KF16",
                formation_size=4, planned_moa="MOA 88",
                takeoff_time=300.0 + jitter(20), mission_duration_s=2400.0,
            ),
            Sortie(
                callsign="SABER21", base_id="SEOSAN", aircraft_type="FA50",
                formation_size=2, planned_moa="MOA 80",
                takeoff_time=900.0 + jitter(30), mission_duration_s=2400.0,
            ),
            Sortie(
                callsign="TIGER31", base_id="SUWON", aircraft_type="F5F",
                formation_size=2, planned_moa="MOA 1",
                takeoff_time=1900.0 + jitter(30), mission_duration_s=2400.0,
            ),
        ]

        delays = [
            # VIPER11 extends: MOA 1 free only at ~2400 s
            DelayInjection(
                report_time=300.0,
                moa_id="MOA 1",
                new_release_time=2400.0 + jitter(60),
            ),
            # COBRA21 short extension: MOA 88 free at ~850 s
            DelayInjection(
                report_time=600.0,
                moa_id="MOA 88",
                new_release_time=850.0 + jitter(30),
            ),
        ]

        civil = [
            CivilFlight(
                callsign="AAR321", aircraft_type="A320", spawn_time=60.0,
                route=route_waypoints(chart, "Y711", "MONSI", "ELPOS"),
                origin="RKSS", destination="RKPC",
                altitude_ft=23000.0, speed_kt=420.0,
            ),
            CivilFlight(
                callsign="KAL851", aircraft_type="B77W", spawn_time=150.0,
                route=route_waypoints(chart, "G597", "AGAVO", "GOGET"),
                origin="ZBAA", destination="RKSI",
                altitude_ft=31000.0, speed_kt=470.0,
            ),
            CivilFlight(
                callsign="JJA1301", aircraft_type="B738", spawn_time=240.0,
                route=route_waypoints(chart, "B576", "RINBO", "SOT"),
                origin="RKPC", destination="RKSS",
                altitude_ft=14000.0, speed_kt=330.0,
            ),
            CivilFlight(
                callsign="CES581", aircraft_type="A320", spawn_time=900.0,
                route=route_waypoints(chart, "Y722", "ATASO", "SOT"),
                origin="ZSPD", destination="RKSI",
                altitude_ft=28000.0, speed_kt=440.0,
            ),
        ]

        if self.civil_is_live:
            civil = []

        winds = {
            "SEOSAN": SurfaceWind(320.0 + jitter(20), 12.0 + jitter(4)),
            "SUWON": SurfaceWind(330.0 + jitter(20), 10.0 + jitter(4)),
        }
        for base_id in airspace.bases:
            winds.setdefault(
                base_id, SurfaceWind(300.0 + jitter(40), 8.0 + rng.uniform(0, 10))
            )

        return SessionPlan(
            airspace=airspace,
            trainee_position=self.position,
            sorties=tuple(sorties),
            civil_flights=tuple(civil),
            delays=tuple(delays),
            seed=self.seed,
            winds=winds,
            # recorded with the session: a replay sees the same radars (and tells it from an IDEAL log)
            session_config={
                "observation": "RADAR_NET",
                "radar_sites": [site.to_record() for site in getattr(self.observation_model, "sites", ())],
            },
        )

    # ------------------------------------------------------------------

    def initialize(self, world: World) -> None:
        if self.live_traffic is not None:
            self.live_traffic.reset()
        if self.observation_model is None:
            from runtime.observation_model import make_observation_model

            self.observation_model = make_observation_model("RADAR_NET", seed=self.seed, radar_sites=self.radar_sites)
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
        simulated = self.simulated
        if simulated is None:
            return False
        if self._world_time >= self.time_limit_s:
            return True
        # every sortie of the trainee handed on, as the simulator's copy of the core's state shows (phase 0-6c4a)
        done = (SortieStatus.WEAPONS_CONTROL, SortieStatus.COMPLETE, SortieStatus.HANDED_OFF)
        return all(
            simulated.core.sortie_status(sortie.callsign) in done
            for sortie in simulated.script.sorties.values()
            if simulated.is_trainee_sortie(sortie)
        )

    def result(self, world: World) -> ScenarioResult:
        simulated = self.simulated
        completed = self.completed(world)

        if simulated is None:
            return ScenarioResult(completed=False, success=False, reason="not loaded")

        mine = [
            s for s in simulated.script.sorties.values()
            if not s.initial_moa_occupant
            and simulated.airspace.position_for_base(s.base_id) == self.position
        ]
        handed = sum(
            1 for s in mine
            if simulated.core.sortie_status(s.callsign) in (SortieStatus.WEAPONS_CONTROL, SortieStatus.COMPLETE)
        )
        reason = f"{handed}/{len(mine)} sorties handed to weapons control"

        return ScenarioResult(
            completed=completed,
            success=completed and handed == len(mine),
            reason=reason,
        )
