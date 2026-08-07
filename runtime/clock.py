from dataclasses import dataclass, field


@dataclass(slots=True)
class SimulationClock:
    tick_rate: int = 1

    tick: int = field(init=False, default=0)
    time: float = field(init=False, default=0.0)

    def __post_init__(self):
        if self.tick_rate <= 0:
            raise ValueError("tick_rate must be positive.")

    @property
    def delta_time(self) -> float:
        return 1.0 / self.tick_rate

    def advance(self) -> None:
        self.tick += 1
        self.time += self.delta_time

    def reset(self) -> None:
        self.tick = 0
        self.time = 0.0