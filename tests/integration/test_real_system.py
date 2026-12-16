"""Integration tests on a REAL system (run by GitHub Actions, see .github/workflows/tests.yml).
Skipped unless TEAMSWATCH_INTEGRATION=1, because they start processes and show windows."""
import os
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from teamswatch.bootstrap import Paths  # noqa: E402
from teamswatch.infrastructure import platforms, posix  # noqa: E402

pytestmark = pytest.mark.skipif(os.environ.get("TEAMSWATCH_INTEGRATION") != "1", reason="real-system integration")
LINUX, MAC = sys.platform.startswith("linux"), sys.platform == "darwin"


def wait_for(condition, seconds=10.0):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.2)
    return False


@pytest.mark.skipif(not (LINUX or MAC), reason="POSIX")
def test_ps_knows_this_process():
    assert posix.process_image(os.getpid()).startswith("python")
    started = posix.process_start_time(os.getpid())
    assert started is not None and abs(started - time.time()) < 600


@pytest.mark.skipif(not LINUX, reason="Linux D-Bus")
def test_dbus_monitor_sees_a_teams_notification():
    from teamswatch.infrastructure.linux import DbusNotificationSource
    source = DbusNotificationSource(["teams-for-linux"])
    source.start()
    time.sleep(1.5)                                   # dbus-monitor needs a moment to subscribe
    subprocess.run(["notify-send", "-a", "teams-for-linux", "Anna Example", "hi, quick question"], check=True)
    subprocess.run(["notify-send", "-a", "Thunderbird", "New mail", "not Teams"], check=True)
    assert wait_for(lambda: len(source.read().toasts) >= 1), "no Teams notification seen on D-Bus"
    texts = [t.text for t in source.read().toasts]
    assert texts == ["Anna Example - hi, quick question"] and source.read().toasts[0].link is None


@pytest.mark.skipif(not LINUX, reason="Linux X11")
def test_xrandr_monitors_under_xvfb():
    from teamswatch.infrastructure.linux import displays
    screens = displays()
    assert screens and all(w > 0 and h > 0 for _, _, w, h in screens)


@pytest.mark.skipif(not MAC, reason="macOS")
def test_mac_displays_and_frontmost_app():
    from teamswatch.infrastructure import macos
    assert macos.displays(), "CoreGraphics returned no display"
    assert macos.MacForeground().teams_in_front() is False      # no Teams on the CI runner


@pytest.mark.skipif(not MAC, reason="macOS")
def test_mac_notification_db_without_full_disk_access_is_explained():
    from teamswatch.infrastructure import macos
    source = macos.MacNotificationDb(macos.database_candidates(os.path.expanduser("~"), macos.darwin_user_dir()),
                                     "/tmp/teams_watch_nc_ci")
    try:
        snapshot = source.read()            # readable (older macOS or access granted): must parse
        assert snapshot.badge is None
    except FileNotFoundError as error:
        assert "Full Disk Access" in str(error)
    except Exception as error:              # sqlite / permission errors are reported, never silent
        assert str(error)


@pytest.mark.skipif(not (LINUX or MAC), reason="tkinter alert is used on macOS / Linux")
def test_real_alert_process_marks_itself_and_closes(tmp_path):
    paths = Paths(temp=str(tmp_path))
    paths.alert_markers = str(tmp_path / "alerts")          # never the repository's own alerts/ folder
    process = subprocess.Popen([sys.executable, paths.alert_py, "--marker-dir", paths.alert_markers,
                                "--no-beep", "--auto-close-ms", "3000"])
    adapters = platforms.build(platforms.detect(), paths)
    assert wait_for(lambda: adapters.alert.is_open()), "alert did not register as open"
    assert process.wait(timeout=30) == 0
    assert os.listdir(paths.alert_markers) == [] and adapters.alert.is_open() is False
