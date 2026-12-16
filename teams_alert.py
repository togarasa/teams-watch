"""Full-screen Teams alert for macOS / Linux (Windows uses blue_alert.ps1). Started by the watcher.
All logic lives in the teamswatch package; see docs/architecture.md."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from teamswatch.bootstrap import run_alert  # noqa: E402

if __name__ == "__main__":
    run_alert(sys.argv[1:])
