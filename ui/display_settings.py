"""
Scope display settings: speed vector length, track history (radar
plots of the last N seconds) and track symbol size.

Changed in the DISPLAY panel (F3; V cycles the vector length) and kept
per user in ~/.atc_simulator/display.json (path: ATC_SIM_DISPLAY; the
desktop app keeps it in its data folder, userdata), so the next session
opens the way the controller left it.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass

import userdata

VECTOR_SECONDS = (0, 15, 30, 60, 120, 240)       # 0 = no vector
HISTORY_SECONDS = (0, 12, 24, 40, 60, 90, 120)   # plots this recent are shown (0 = none)
SYMBOL_SIZES = ("S", "M", "L", "XL")
SYMBOL_PX = {"S": 12, "M": 15, "L": 18, "XL": 22}
DOT_RADIUS = {"S": 1, "M": 2, "L": 2, "XL": 3}

OPTIONS = {
    "vector_s": VECTOR_SECONDS,
    "history_s": HISTORY_SECONDS,
    "symbol_size": SYMBOL_SIZES,
}


def default_path() -> str:
    """ATC_SIM_DISPLAY, else the desktop app's data folder (userdata), else ~/.atc_simulator."""
    return os.environ.get("ATC_SIM_DISPLAY") or userdata.location(
        "display.json", os.path.join(os.path.expanduser("~"), ".atc_simulator", "display.json"))


@dataclass
class DisplaySettings:
    vector_s: int = 30
    history_s: int = 40
    symbol_size: str = "M"

    # -- changing ---------------------------------------------------------

    def step(self, name: str, delta: int) -> None:
        """Next / previous option of a setting, stopping at the ends."""
        options = OPTIONS[name]
        index = options.index(getattr(self, name))
        setattr(self, name, options[max(0, min(len(options) - 1, index + delta))])

    def cycle_vector(self) -> None:
        """V key: next vector length, back to OFF after the longest."""
        index = VECTOR_SECONDS.index(self.vector_s)
        self.vector_s = VECTOR_SECONDS[(index + 1) % len(VECTOR_SECONDS)]

    # -- derived ----------------------------------------------------------

    @property
    def vector_minutes(self) -> float:
        return self.vector_s / 60.0

    @property
    def symbol_px(self) -> int:
        return SYMBOL_PX[self.symbol_size]

    @property
    def dot_radius(self) -> int:
        return DOT_RADIUS[self.symbol_size]

    def vector_label(self) -> str:
        if self.vector_s == 0:
            return "OFF"
        return f"{self.vector_s} s" if self.vector_s < 60 else f"{self.vector_s // 60} MIN"

    def history_label(self) -> str:
        return "OFF" if self.history_s == 0 else f"{self.history_s} s"

    # -- storage ----------------------------------------------------------

    @classmethod
    def load(cls, path: str | None = None) -> "DisplaySettings":
        """Saved settings; defaults for anything missing or not an option."""
        settings = cls()
        try:
            with open(path or default_path(), encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return settings
        if isinstance(data, dict):
            for name, options in OPTIONS.items():
                if data.get(name) in options:
                    setattr(settings, name, data[name])
        return settings

    def save(self, path: str | None = None) -> bool:
        path = path or default_path()
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(asdict(self), handle, indent=1)
        except OSError:
            return False
        return True
