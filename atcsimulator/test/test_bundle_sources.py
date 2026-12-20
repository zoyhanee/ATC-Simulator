"""
The app bundle holds only the folders pyproject.toml lists (Briefcase copies each source folder into
the app by its last name, interfaces/generated/python/atc as `atc`). Laid out that way, without the
source tree on the path and with the tests removed, the app still starts and runs a session.
"""

import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def app_config() -> dict:
    with open(ROOT / "pyproject.toml", "rb") as handle:
        return tomllib.load(handle)["tool"]["briefcase"]["app"]["atcsimulator"]


def test_the_listed_sources_are_the_app(tmp_path) -> None:
    app = tmp_path / "app"
    for source in app_config()["sources"]:
        shutil.copytree(ROOT / source, app / Path(source).name,
                        ignore=shutil.ignore_patterns("__pycache__", "test"))
    home = tmp_path / "home"
    home.mkdir()
    environ = {k: v for k, v in os.environ.items() if not k.startswith(("ATC_", "PYTHON"))}
    environ.update(HOME=str(home), SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYTHONPATH=str(app),
                   PYTHONDONTWRITEBYTECODE="1")
    shot = tmp_path / "shot.png"
    done = subprocess.run(
        [sys.executable, "-m", "atcsimulator", "--screenshot", str(shot), "--sim-seconds", "5"],
        cwd=tmp_path, env=environ, capture_output=True, text=True, timeout=300, check=False,
    )
    assert done.returncode == 0, done.stderr[-3000:]
    assert shot.is_file()


def test_the_cleanup_globs_find_the_tests() -> None:
    """Every test folder of a shipped package is under one of the cleanup globs' depths."""

    config = app_config()
    depths = {glob.count("*/") for glob in config["cleanup_paths"]}
    for source in config["sources"]:
        base = ROOT / source
        for test_dir in base.rglob("test"):
            if test_dir.is_dir():
                assert len(test_dir.relative_to(base).parts) in depths, test_dir
