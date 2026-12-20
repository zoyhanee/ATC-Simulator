"""
What the program writes for its user goes to the source tree's places, or all under one data folder
when ATC_SIM_DATA_DIR is set (the desktop app, whose working folder it may not write to).
"""

import os

import userdata
from operations.day_plan import PLAN_DIR, plan_dir
from scenario.session_setup import SessionSetup
from sim.host import SimulatorHost
from ui import display_settings

DRILL = SessionSetup(scenario="DRILL-CONFLICT")


def test_source_tree_places_without_a_data_folder(monkeypatch) -> None:
    monkeypatch.delenv(userdata.DATA_DIR_ENV, raising=False)
    monkeypatch.delenv("ATC_SIM_DISPLAY", raising=False)
    assert userdata.data_dir() is None
    assert plan_dir() == PLAN_DIR == "plans"
    assert display_settings.default_path() == os.path.join(os.path.expanduser("~"), ".atc_simulator", "display.json")


def test_everything_under_the_data_folder(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv(userdata.DATA_DIR_ENV, str(tmp_path))
    monkeypatch.delenv("ATC_SIM_DISPLAY", raising=False)
    assert userdata.data_dir() == str(tmp_path)
    assert plan_dir() == str(tmp_path / "plans")
    assert display_settings.default_path() == str(tmp_path / "display.json")


def test_an_explicit_display_path_still_wins(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv(userdata.DATA_DIR_ENV, str(tmp_path))
    monkeypatch.setenv("ATC_SIM_DISPLAY", str(tmp_path / "elsewhere.json"))
    assert display_settings.default_path() == str(tmp_path / "elsewhere.json")


def test_session_logs_go_to_the_data_folder(monkeypatch, tmp_path) -> None:
    from bus import InProcessBus

    monkeypatch.setenv(userdata.DATA_DIR_ENV, str(tmp_path))
    host = SimulatorHost(InProcessBus(), DRILL, record=False)
    try:
        assert host.log_dir == str(tmp_path / "sessions")
    finally:
        host.close()
    monkeypatch.delenv(userdata.DATA_DIR_ENV)
    host = SimulatorHost(InProcessBus(), DRILL, record=False)
    try:
        assert host.log_dir == "logs"
    finally:
        host.close()
    host = SimulatorHost(InProcessBus(), DRILL, record=False, log_dir=str(tmp_path / "given"))
    try:
        assert host.log_dir == str(tmp_path / "given")
    finally:
        host.close()
