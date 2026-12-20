"""
Start-up of the desktop app: its data folder, its bus, its options, a crash report.

A packaged app starts with "/" as its working folder and, in the App Sandbox, may write only in
its container. So the data folder is set (ATC_SIM_DATA_DIR) and made the working folder before
the console is imported, and the console runs the simulator in this process on the in-process
bus: a sandboxed app that started other processes or opened DDS sockets would need entitlements
the App Store review asks reasons for, and the training session does not need them.
"""

from __future__ import annotations

import os
import sys
import time
import traceback
from pathlib import Path

import userdata
from atcsimulator import APP_NAME

# options of the source tree's console that join or start other processes (DDS): not in the app
PROCESS_OPTIONS = ("--remote", "--spawn-sim")


def default_data_dir(platform: str = sys.platform, home: str | None = None, environ=None) -> Path:
    """
    The app's data folder: Application Support on macOS (inside the container when sandboxed,
    where the home folder is the container's), %APPDATA% on Windows, XDG_DATA_HOME elsewhere.
    """

    environ = os.environ if environ is None else environ
    home_dir = Path(home if home is not None else os.path.expanduser("~"))
    if platform == "darwin":
        return home_dir / "Library" / "Application Support" / APP_NAME
    if platform.startswith("win"):
        base = environ.get("APPDATA")
        return Path(base) / APP_NAME if base else home_dir / "AppData" / "Roaming" / APP_NAME
    base = environ.get("XDG_DATA_HOME")
    return (Path(base) if base else home_dir / ".local" / "share") / "atc-simulator"


def prepare(environ=None) -> Path:
    """
    Set up the process for the app: its data folder (made, and the working folder), the in-process
    bus, no .pyc files written next to the code (the app bundle is read-only and signed).
    """

    environ = os.environ if environ is None else environ
    folder = Path(environ.get(userdata.DATA_DIR_ENV) or default_data_dir(environ=environ))
    folder.mkdir(parents=True, exist_ok=True)
    environ[userdata.DATA_DIR_ENV] = str(folder)
    environ["ATC_BUS"] = "inproc"
    sys.dont_write_bytecode = True
    os.chdir(folder)
    return folder


def app_arguments(argv: list[str]) -> list[str]:
    """
    The console's options for the app. macOS may add a process serial number (-psn_...) to an
    app it launches; options that join or start other processes are refused.
    """

    arguments = [a for a in argv if not a.startswith("-psn_")]
    refused = [a for a in arguments if a in PROCESS_OPTIONS]
    if refused:
        raise SystemExit(f"{APP_NAME}: {' '.join(refused)} is for the source tree (python -m ui.app), not the app")
    return arguments


def write_crash_report(folder: Path, error: BaseException) -> Path:
    """The traceback of an error that ended the app, in the data folder's crashes/."""

    crashes = folder / "crashes"
    crashes.mkdir(parents=True, exist_ok=True)
    path = crashes / f"crash_{time.strftime('%Y%m%d_%H%M%S')}.txt"
    path.write_text("".join(traceback.format_exception(error)), encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    arguments = app_arguments(argv)
    folder = prepare()
    try:
        from ui import (
            app as console,  # after prepare(): the console reads the data folder and the bus
        )

        console.main(arguments, first_run_help=True)
    except (SystemExit, KeyboardInterrupt):
        raise
    except BaseException as error:
        report = write_crash_report(folder, error)
        print(f"{APP_NAME}: the app stopped on an error; report: {report}", file=sys.stderr)
        raise
    return 0
