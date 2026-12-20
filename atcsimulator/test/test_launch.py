"""
The desktop app's start-up (atcsimulator.launch): its data folder, the in-process bus, its options,
and a run that writes nothing outside its data folder (the App Sandbox lets it write only there).
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

import userdata
from atcsimulator import APP_NAME, launch

ROOT = Path(__file__).resolve().parents[2]


def test_data_folder_per_platform(tmp_path) -> None:
    home = str(tmp_path)
    assert launch.default_data_dir("darwin", home, {}) == tmp_path / "Library" / "Application Support" / APP_NAME
    assert launch.default_data_dir("win32", home, {"APPDATA": str(tmp_path / "roaming")}) == tmp_path / "roaming" / APP_NAME
    assert launch.default_data_dir("linux", home, {}) == tmp_path / ".local" / "share" / "atc-simulator"
    assert launch.default_data_dir("linux", home, {"XDG_DATA_HOME": str(tmp_path / "x")}) == tmp_path / "x" / "atc-simulator"


def test_arguments_drop_the_process_serial_number_and_refuse_other_processes() -> None:
    assert launch.app_arguments(["-psn_0_12345", "--no-setup"]) == ["--no-setup"]
    for option in launch.PROCESS_OPTIONS:
        with pytest.raises(SystemExit):
            launch.app_arguments([option])


def test_prepare_sets_the_data_folder_and_the_in_process_bus(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    environ = {"HOME": str(tmp_path), userdata.DATA_DIR_ENV: str(tmp_path / "data"), "ATC_BUS": "dds"}
    dont_write = sys.dont_write_bytecode
    try:
        folder = launch.prepare(environ)
    finally:
        sys.dont_write_bytecode = dont_write
    assert folder == tmp_path / "data" and folder.is_dir()
    assert environ["ATC_BUS"] == "inproc" and Path.cwd() == folder


def test_a_crash_report_is_written_in_the_data_folder(tmp_path) -> None:
    try:
        raise RuntimeError("boom")
    except RuntimeError as error:
        report = launch.write_crash_report(tmp_path, error)
    assert report.parent == tmp_path / "crashes"
    assert "RuntimeError: boom" in report.read_text(encoding="utf-8")


def test_the_app_writes_only_in_its_data_folder(tmp_path) -> None:
    """A packaged app starts in a folder it may not write to: nothing lands there, the session log goes to the data folder."""

    home, start = tmp_path / "home", tmp_path / "start"
    home.mkdir()
    start.mkdir()
    shot = tmp_path / "shot.png"
    environ = {k: v for k, v in os.environ.items() if k not in (userdata.DATA_DIR_ENV, "ATC_BUS", "XDG_DATA_HOME")}
    environ.update(HOME=str(home), SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy",
                   PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1")
    done = subprocess.run(
        [sys.executable, "-m", "atcsimulator", "--screenshot", str(shot), "--sim-seconds", "5",
         "--scenario", "DRILL-CONFLICT"],
        cwd=start, env=environ, capture_output=True, text=True, timeout=300, check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert shot.is_file()
    assert list(start.iterdir()) == []
    data = home / ".local" / "share" / "atc-simulator"
    logs = list((data / "sessions").glob("session_DRILL-CONFLICT_*.jsonl"))
    assert len(logs) == 1
    written = {p.relative_to(home) for p in home.rglob("*") if p.is_file()}
    assert all(str(p).startswith(str(data.relative_to(home))) for p in written), written
