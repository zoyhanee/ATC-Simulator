"""
What a training session is started with (phase 0-4d2): the scenario, the setup screen's
settings (WAOSessionConfig with the confirmed day plan), the civil traffic and the AI WAO.

The console sends it to the simulator (SimControl SC_LOAD) and the simulator reports the
session's (SimStatus.setup_json) as JSON, so a console in another process can open the setup
screen with the running session's values.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, fields

from operations.day_plan import DayPlan
from scenario.sortie_plan import WAOSessionConfig

TRAFFIC_MODES = ("SIM", "LIVE", "REPLAY")


@dataclass
class SessionSetup:
    scenario: str = "WAO1"
    config: WAOSessionConfig = field(default_factory=WAOSessionConfig)
    traffic: str = "SIM"            # SIM (scripted), LIVE (adsb.lol), REPLAY (session log)
    ai: bool = False
    seed: int = 7                   # the scripted and drill scenarios (a WAO session: config.seed)

    def to_dict(self) -> dict:
        config = {f.name: getattr(self.config, f.name) for f in fields(self.config) if f.name != "day_plan"}
        plan = self.config.day_plan
        if plan is not None:
            config["day_plan"] = plan.to_dict()
        return {"scenario": self.scenario, "config": config, "traffic": self.traffic, "ai": self.ai, "seed": self.seed}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, ensure_ascii=False, default=str)

    @classmethod
    def from_dict(cls, data: dict) -> SessionSetup:
        names = {f.name for f in fields(WAOSessionConfig)}
        values = {k: v for k, v in dict(data.get("config") or {}).items() if k in names}
        plan = values.pop("day_plan", None)
        config = WAOSessionConfig(**values)
        if plan is not None:
            config.day_plan = DayPlan.from_dict(plan)
            config.day_plan.source = str(plan.get("source") or config.day_plan.source)
        traffic = str(data.get("traffic") or "SIM")
        if traffic not in TRAFFIC_MODES:
            raise ValueError(f"traffic {traffic!r}")
        return cls(scenario=str(data.get("scenario") or "WAO1"), config=config, traffic=traffic,
                   ai=bool(data.get("ai", False)), seed=int(data.get("seed", 7)))

    @classmethod
    def from_json(cls, text: str) -> SessionSetup:
        return cls.from_dict(json.loads(text))
