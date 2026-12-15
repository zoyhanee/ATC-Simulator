"""
The console's side of the simulator control channel (phase 0-4d2,
docs/architecture/21_phase0_engine_split.md §14.7).

Training control (pause, speed, restart, loading a scenario) and the instructor's actions
(runway, wind, AI WAO, civil traffic) are not control inputs of the trainee's position, so they
do not go to the core as ControlInput: they are SimControl requests to the simulator. The
simulator answers with its SimStatus (state, speed, scenario, the outcome of the last request)
and, for the instructor, the InstructorPicture (ground truth, score, the AI WAO's reasons),
which is read only while the console shows it.
"""

from __future__ import annotations

import secrets

from bus import topics, v1

K = v1.SimControlKind


class SimLink:
    def __init__(self, bus, name: str = "console") -> None:
        self.bus = bus
        self.name = name
        self._status = bus.reader(topics.SIM_STATUS)
        self._instructor = None
        self.status: v1.SimStatus | None = None
        self.instructor: v1.InstructorPicture | None = None
        self._seq = 0
        # request ids stay unique when a console starts again (the simulator's last statuses are kept)
        self._token = secrets.token_hex(3)
        # what the console asked for and the simulator has not answered yet: a second key press
        # acts on it, not on the older status (pause, speed, AI)
        self._expected: dict[str, tuple[str, object]] = {}
        self._sent: set[str] = set()          # own requests whose outcome has not come yet
        self._refused: list[str] = []

    # -- reading ---------------------------------------------------------------

    def update(self) -> bool:
        """Apply what arrived; whether anything did."""
        changed = False
        for status in self._status.take():
            self.status = status
            changed = True
            self._expected = {field: (request_id, value) for field, (request_id, value) in self._expected.items()
                              if request_id != status.last_request_id}
            if status.last_request_id in self._sent:
                self._sent.discard(status.last_request_id)
                if not status.last_request_ok:
                    self._refused.append(status.last_request_note)
        if self._instructor is not None:
            pictures = self._instructor.take()
            if pictures:
                self.instructor = pictures[-1]
                changed = True
        return changed

    def want_instructor(self, wanted: bool) -> None:
        """Read the InstructorPicture only while it is shown (the simulator builds it only then)."""
        if wanted and self._instructor is None:
            self._instructor = self.bus.reader(topics.INSTRUCTOR)
        elif not wanted and self._instructor is not None:
            self._instructor.close()
            self._instructor = None
            self.instructor = None

    def take_refusals(self) -> list[str]:
        """Why the simulator refused own requests since the last call."""
        refused, self._refused = self._refused, []
        return refused

    # -- the simulator's state ---------------------------------------------------

    def _expect(self, field: str, request_id: str, value) -> str:
        self._expected[field] = (request_id, value)
        return request_id

    @property
    def paused(self) -> bool:
        if "paused" in self._expected:
            return self._expected["paused"][1]
        return self.status is not None and self.status.state == v1.SimRunState.SR_PAUSED

    @property
    def finished(self) -> bool:
        return self.status is not None and self.status.state == v1.SimRunState.SR_COMPLETE

    @property
    def speed(self) -> int:
        if "speed" in self._expected:
            return self._expected["speed"][1]
        return self.status.speed if self.status is not None else 1

    @property
    def ai_enabled(self) -> bool:
        if "ai" in self._expected:
            return self._expected["ai"][1]
        return self.status is not None and self.status.ai_enabled

    @property
    def replay(self) -> bool:
        return self.status is not None and self.status.replay

    # -- requests ----------------------------------------------------------------

    def request(self, kind: v1.SimControlKind, **fields) -> str:
        """Send one SimControl; its request id (the outcome comes with a later SimStatus)."""
        self._seq += 1
        request_id = f"{self.name[:20]}.{self._token}.{self._seq}"[:32]
        values = {"speed": 0, "base_id": "", "runway": "", "wind_direction_deg": 0.0, "wind_speed_kt": 0.0,
                  "enabled": False, "traffic": "", "note_kind": "", "data_json": ""}
        values.update(fields)
        self.bus.publish(topics.SIM_CONTROL, v1.SimControl(request_id=request_id, kind=kind, **values))
        self._sent.add(request_id)
        return request_id

    def pause(self) -> str:
        return self._expect("paused", self.request(K.SC_PAUSE), True)

    def resume(self) -> str:
        return self._expect("paused", self.request(K.SC_RESUME), False)

    def step(self) -> str:
        return self.request(K.SC_STEP)

    def set_speed(self, speed: int) -> str:
        return self._expect("speed", self.request(K.SC_SET_SPEED, speed=int(speed)), int(speed))

    def reset(self) -> str:
        return self.request(K.SC_RESET)

    def load(self, setup_json: str) -> str:
        return self.request(K.SC_LOAD, data_json=setup_json)

    def set_runway(self, base_id: str, runway: str | None) -> str:
        return self.request(K.SC_SET_RUNWAY, base_id=base_id, runway=runway or "")

    def set_wind(self, base_id: str, direction_deg: float, speed_kt: float) -> str:
        return self.request(K.SC_SET_WIND, base_id=base_id, wind_direction_deg=float(direction_deg),
                            wind_speed_kt=float(speed_kt))

    def set_ai(self, enabled: bool) -> str:
        return self._expect("ai", self.request(K.SC_SET_AI, enabled=bool(enabled)), bool(enabled))

    def set_traffic(self, traffic: str) -> str:
        return self.request(K.SC_SET_TRAFFIC, traffic=traffic)

    def note(self, kind: str, data_json: str) -> str:
        """A note for the session log (the trainee's R/T phraseology of a clearance)."""
        return self.request(K.SC_NOTE, note_kind=kind, data_json=data_json)
