"""
ATC Simulator as a desktop app (the Mac App Store build, docs/distribution/macos_app_store.md).

    python -m atcsimulator             # what the app runs: the training console, simulator in the same process

The app is the training console (ui.app) with the simulator inside it on the in-process bus: no
other process, no DDS network. What it writes for its user (session logs, day plans, display
settings, crash reports) goes to its own data folder (userdata), set here before anything else.
"""

__version__ = "1.0.0"
APP_NAME = "ATC Simulator"
