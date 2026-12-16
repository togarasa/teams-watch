"""Teams watcher settings window. Start: pythonw teams_watch_gui.pyw [--start]
All logic lives in the teamswatch package; see docs/architecture.md."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from teamswatch.bootstrap import run_gui  # noqa: E402

if __name__ == "__main__":
    run_gui(sys.argv)
