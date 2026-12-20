"""
Where the program keeps what it writes for its user: session logs, day flight plans, display settings.

Run from the source tree, nothing changes: logs/ and plans/ under the working folder, the display
settings in ~/.atc_simulator. The desktop app (python -m atcsimulator, the Mac App Store build) sets
ATC_SIM_DATA_DIR to its own folder (Application Support), because a packaged app's working folder is
not one it may write to (the App Sandbox lets it write only in its container). With ATC_SIM_DATA_DIR
set, session logs (also a separate core's part, python -m corehost), day plans and display settings go
under that one folder (ATC_SIM_DISPLAY, when set, still names the display settings file).
"""

from __future__ import annotations

import os

DATA_DIR_ENV = "ATC_SIM_DATA_DIR"


def data_dir() -> str | None:
    """The user's data folder when one is set (ATC_SIM_DATA_DIR), else None (the source tree's places)."""
    return os.environ.get(DATA_DIR_ENV) or None


def location(name: str, default: str) -> str:
    """`name` in the user's data folder when one is set, else `default`."""
    folder = data_dir()
    return os.path.join(folder, name) if folder else default


__all__ = ["DATA_DIR_ENV", "data_dir", "location"]
