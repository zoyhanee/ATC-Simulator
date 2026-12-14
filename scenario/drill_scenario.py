"""
Short WAO console drills on flight plans (phase 0-3e). They replace the
retired demo scenarios (ARRIVAL, CONFLICT), whose aircraft had no flight
plan, so every aircraft here is a flight the core knows.

* TRANSIT : one WAO1 sortie (FALCON01, Suwon -> MOA 88) to accept from
            base departure, clear to its MOA and hand to the weapons
            controller.
* CONFLICT: the same sortie, and once it flies direct to its MOA under
            the trainee a civil flight is filed on a converging course
            (sim.encounters): a separation instruction is needed.

The sortie takes off a minute after the start; the drill ends when it is
handed to weapons control or after 30 minutes. The drills are for the WAO1
position (the sortie flies in WAO1's sector). The drill and the encounter
parameters go into the session config, so a replay rebuilds the same drill. Live civil ADS-B traffic
(live_traffic) can run alongside, as in the full WAO scenario. The trainee
sees the radar picture (RADAR_NET observation, phase 0-4: the console reads
the core's system tracks).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from operations.data.korea_mcrc import build_airspace
from operations.operations import Operations
from operations.runway import SurfaceWind
from operations.sortie import Sortie
from scenario.wao_scenario import WAOScenario

DRILLS = ("TRANSIT", "CONFLICT")


@dataclass(slots=True)
class DrillScenario(WAOScenario):
    drill: str = "TRANSIT"
    time_limit_s: float = 1800.0
    encounter_params: dict = field(default_factory=dict)
    observation: str = "RADAR_NET"         # IDEAL for a drill log recorded before phase 0-4
    radar_sites: list | None = None        # site records of a recorded session (None: default list)
    observation_model: object | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        if self.drill not in DRILLS:
            raise ValueError(f"unknown drill {self.drill!r} (one of {', '.join(DRILLS)})")
        if self.position != "WAO1":
            raise ValueError(f"the drills are for WAO1, not {self.position!r}")
        from runtime.observation_model import make_observation_model

        self.observation_model = make_observation_model(self.observation, seed=self.seed, radar_sites=self.radar_sites)

    def build_operations(self) -> Operations:
        from sim.encounters import EncounterInjector

        airspace = build_airspace(["MOA 88"])
        sortie = Sortie(
            callsign="FALCON01", base_id="SUWON", aircraft_type="F5E", formation_size=2,
            planned_moa="MOA 88", takeoff_time=60.0, mission_duration_s=2400.0,
        )
        operations = Operations(
            airspace=airspace,
            sorties=[sortie],
            trainee_position=self.position,
            civil_flights=[],
            seed=self.seed,
            winds={base_id: SurfaceWind(320.0, 10.0) for base_id in airspace.bases},
            live_traffic=self.live_traffic,
        )
        operations.session_config = {
            "drill": self.drill, "position": self.position, "seed": self.seed, "observation": self.observation,
            "radar_sites": [site.to_record() for site in getattr(self.observation_model, "sites", ())],
        }
        if self.drill == "CONFLICT":
            operations.encounters = EncounterInjector(seed=f"drill/{self.seed}", **self.encounter_params)
            operations.session_config["encounter_params"] = operations.encounters.params()
        return operations
