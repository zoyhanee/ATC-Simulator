"""
The console's side of the simulator control channel (phase 0-4d2,
docs/architecture/21_phase0_engine_split.md §14.7).

Training control (pause, speed, restart, loading a scenario) and the instructor's actions
(runway, wind, AI WAO, civil traffic) are not control inputs of the trainee's position, so they
do not go to the core as ControlInput: they are SimControl requests to the simulator. The
simulator answers with its SimStatus (state, speed, scenario, the outcome of the last request)
and, for the instructor, the InstructorPicture (ground truth, score, the AI WAO's reasons),
which is read only while the console shows it.

The simulator may run in another process (0-4d3): a request that got no answer is sent again
(on DDS the first one may go before the console's writer and the simulator's reader have met);
the simulator answers a request it already carried out again without carrying it out twice.
The running session's setup comes apart from the status, as SimSetup.
"""

from __future__ import annotations

import secrets
import time

from bus import Disposed, topics, v1
from console.picture import sent_ns

K = v1.SimControlKind
RESEND_S = 1.0                   # a request with no answer after this many wall seconds goes again
RESEND_LIMIT = 30                # sent again at most this often (about 30 s), then given up ("no answer")


class SimLink:
    def __init__(self, bus, name: str = "console", clock=time.monotonic) -> None:
        self.bus = bus
        self.name = name
        self._clock = clock
        self._status = bus.reader(topics.SIM_STATUS)
        self._setup = bus.reader(topics.SIM_SETUP)
        self._instructor = None
        self.status: v1.SimStatus | None = None
        self.setup_json: str | None = None       # the running session's setup (SimSetup), None before it came
        # when the last status and setup were written (DDS; None on the in-process bus)
        self._status_ns: int | None = None
        self._setup_ns: int | None = None
        self.instructor: v1.InstructorPicture | None = None
        self._seq = 0
        # request ids stay unique when a console starts again (the simulator's last statuses are kept)
        self._token = secrets.token_hex(3)
        # what the console asked for and the simulator has not answered yet: a second key press
        # acts on it, not on the older status (pause, speed, AI)
        self._expected: dict[str, tuple[str, object]] = {}
        # own requests whose outcome has not come yet: request id -> [message, last sent, times sent]
        self._outstanding: dict[str, list] = {}
        self._refused: list[str] = []

    def close(self) -> None:
        """Stop reading (a console that closes on a bus that others go on using)."""
        for reader in (self._status, self._setup, self._instructor):
            if reader is not None:
                reader.close()
        self._instructor = None

    # -- reading ---------------------------------------------------------------

    def update(self) -> bool:
        """Apply what arrived; whether anything did."""
        changed = False
        for status in self._status.take():
            changed = True
            if isinstance(status, Disposed):       # the simulator's process stopped
                self.status, self._status_ns = None, None
                continue
            self.status = status
            self._status_ns = sent_ns(status)
            self._answered(status.last_request_id)
            if self._outstanding.pop(status.last_request_id, None) is not None and not status.last_request_ok:
                self._refused.append(status.last_request_note)
        for setup in self._setup.take():
            changed = True
            if isinstance(setup, Disposed):
                self.setup_json, self._setup_ns = None, None
                continue
            self.setup_json = setup.setup_json
            self._setup_ns = sent_ns(setup)
        self._send_again()
        if self._instructor is not None:
            pictures = self._instructor.take()
            if pictures:
                self.instructor = pictures[-1]
                changed = True
        return changed

    def _answered(self, request_id: str) -> None:
        self._expected = {field: (rid, value) for field, (rid, value) in self._expected.items() if rid != request_id}

    def _send_again(self) -> None:
        """Requests with no answer go again; after RESEND_LIMIT times they are given up."""
        now = self._clock()
        for request_id, entry in list(self._outstanding.items()):
            message, sent_at, times = entry
            if now - sent_at < RESEND_S:
                continue
            if times > RESEND_LIMIT:
                del self._outstanding[request_id]
                self._answered(request_id)
                self._refused.append("no answer from the simulator")
                continue
            self.bus.publish(topics.SIM_CONTROL, message)
            entry[1], entry[2] = now, times + 1

    @property
    def ready(self) -> bool:
        """The simulator has answered once (its status and the session's setup are here)."""
        return self.status is not None and self.setup_json is not None

    def caught_up(self, session_ns: int | None) -> bool:
        """
        The status and setup are the session's own, not the one before (a load: the new
        SessionInfo can come before them on DDS, where topics keep no order between them).
        """

        if session_ns is None:
            return True
        return (self._status_ns is not None and self._status_ns >= session_ns
                and self._setup_ns is not None and self._setup_ns >= session_ns)

    @property
    def pending(self) -> bool:
        """Own requests whose outcome has not come yet."""
        return bool(self._outstanding)

    def answered(self, request_id: str) -> bool:
        return request_id not in self._outstanding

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
        request_id = f"{self.name[:16]}.{self._token}.{self._seq}"[:32]     # seq up to 8 digits
        values = {"speed": 0, "base_id": "", "runway": "", "wind_direction_deg": 0.0, "wind_speed_kt": 0.0,
                  "enabled": False, "traffic": "", "note_kind": "", "data_json": ""}
        values.update(fields)
        message = v1.SimControl(request_id=request_id, kind=kind, **values)
        self.bus.publish(topics.SIM_CONTROL, message)
        self._outstanding[request_id] = [message, self._clock(), 1]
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
