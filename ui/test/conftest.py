import os
import tempfile

# UI tests start from the default display settings and never write the
# developer's own ~/.atc_simulator/display.json.
os.environ["ATC_SIM_DISPLAY"] = os.path.join(tempfile.mkdtemp(prefix="atc_display_"), "display.json")
