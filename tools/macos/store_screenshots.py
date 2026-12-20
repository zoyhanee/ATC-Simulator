"""
App Store screenshots of the desktop app (16:10, 1440x900: a size the Mac App Store takes).

    python -m tools.macos.store_screenshots                 # dist/screenshots/01_setup.png ...
    python -m tools.macos.store_screenshots --out DIR --size 2880x1800

Run it on a Mac: the console draws with the system fonts (Menlo, Apple SD Gothic Neo), and the
screenshots should show what a Mac user sees. Each shot is a headless run of the console
(python -m ui.app --screenshot) with no session log written.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# (file, the console's options): the setup screen, a running WAO1 session with the AI WAO, the
# day flight plan editor, a busy WAO6 sector with strips and the MOA timeline, the whole KADIZ
SHOTS = [
    ("01_setup", ["--setup", "--scenario", "WAO6"]),
    ("02_wao1_session", ["--no-setup", "--scenario", "WAO1", "--ai", "--sim-seconds", "720", "--select", "FALCON A"]),
    ("03_plan_editor", ["--plan-editor", "--scenario", "WAO6"]),
    ("04_wao6_hard", ["--no-setup", "--scenario", "WAO6", "--difficulty", "HARD", "--ai", "--sim-seconds", "1500"]),
    ("05_kadiz", ["--no-setup", "--scenario", "WAO1", "--ai", "--sim-seconds", "900", "--range", "900",
                  "--center", "36.0,127.8"]),
]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.macos.store_screenshots", description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", default=str(ROOT / "dist" / "screenshots"))
    parser.add_argument("--size", default="1440x900", help="WxH, 16:10 (1280x800, 1440x900, 2560x1600, 2880x1800)")
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    failed = 0
    with tempfile.TemporaryDirectory() as data:
        environ = dict(os.environ, ATC_SIM_DATA_DIR=data, ATC_BUS="inproc", PYTHONPATH=str(ROOT))
        for name, options in SHOTS:
            target = out / f"{name}.png"
            command = [sys.executable, "-m", "ui.app", "--screenshot", str(target), "--size", args.size,
                       "--no-record", *options]
            done = subprocess.run(command, cwd=ROOT, env=environ, capture_output=True, text=True, check=False)
            if done.returncode != 0 or not target.exists():
                failed += 1
                print(f"FAILED {name}: {done.stderr.strip().splitlines()[-1:] or done.returncode}", file=sys.stderr)
            else:
                print(target)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
