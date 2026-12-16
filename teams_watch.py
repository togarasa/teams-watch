"""Teams watcher (background). Start: python teams_watch.py   Stop: settings window or `teams_watch.py --stop`
All logic lives in the teamswatch package; see docs/architecture.md."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from teamswatch.bootstrap import run_watcher  # noqa: E402

if __name__ == "__main__":
    run_watcher(argv=sys.argv[1:])
