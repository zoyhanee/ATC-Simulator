"""The desktop app's entry point (Briefcase runs `python -m atcsimulator`)."""

from __future__ import annotations

import sys

from atcsimulator.launch import main

if __name__ == "__main__":
    sys.exit(main())
