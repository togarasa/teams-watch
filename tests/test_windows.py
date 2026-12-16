"""Windows adapters. The real-API tests run only on Windows; the pure parts run everywhere."""
import base64
import os
import sys
import time

import pytest

from conftest import DEAD_PID
from teamswatch.domain.settings import DEFAULTS
from teamswatch.infrastructure import windows

on_windows = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")


# ------------------------------------------------------------------ real API (Windows only)
@on_windows
def test_process_image_real_and_dead():
    assert windows.process_image(os.getpid()) in ("python.exe", "pythonw.exe")
    assert windows.process_image(DEAD_PID) is None
    assert windows.process_image("junk") is None and windows.process_image(2 ** 70) is None


@on_windows
def test_process_image_api_failures(monkeypatch):
    import ctypes
    monkeypatch.setattr(ctypes.windll.kernel32, "QueryFullProcessImageNameW", lambda *a: 0)
    assert windows.process_image(os.getpid()) is None
    monkeypatch.setattr(ctypes.windll.kernel32, "OpenProcess", lambda *a: 0)
    assert windows.process_image(os.getpid()) is None


@on_windows
def test_process_start_time():
    started = windows.process_start_time(os.getpid())
    assert started is not None and started <= time.time() and time.time() - started < 3600 * 24
    # an ended process may still answer while a handle to it is open; is_python checks the image first
    assert windows.process_start_time("junk") is None and windows.process_start_time(2 ** 70) is None


@on_windows
def test_process_start_time_api_failures(monkeypatch):
    import ctypes
    monkeypatch.setattr(ctypes.windll.kernel32, "GetProcessTimes", lambda *a: 0)
    assert windows.process_start_time(os.getpid()) is None
    monkeypatch.setattr(ctypes.windll.kernel32, "OpenProcess", lambda *a: 0)
    assert windows.process_start_time(os.getpid()) is None


@on_windows
def test_foreground_real():
    assert windows.WindowsForeground().teams_in_front() in (True, False)
    assert isinstance(windows.foreground_pid(), int)


# ------------------------------------------------------------------ pure parts (any OS)
def test_foreground_decision():
    assert windows.WindowsForeground(lambda pid: "ms-teams.exe", lambda: 1).teams_in_front() is True
    assert windows.WindowsForeground(lambda pid: "chrome.exe", lambda: 1).teams_in_front() is False
    assert windows.WindowsForeground(lambda pid: None, lambda: 1).teams_in_front() is False


def test_paths():
    env = {"LOCALAPPDATA": "L", "APPDATA": "A", "USERPROFILE": "U"}
    assert windows.notification_db(env).startswith("L") and windows.notification_db(env).endswith("wpndatabase.db")
    assert windows.startup_folder(env).startswith("A") and windows.startup_folder(env).endswith("Startup")
    assert windows.desktop_folder(env, shell=lambda: "") == os.path.join("U", "Desktop")
    assert windows.desktop_folder(env, shell=lambda: "D:/OneDrive/Desktop") == "D:/OneDrive/Desktop"


def test_gui_python():
    assert windows.gui_python("C:/py/python.exe", exists=lambda p: True).endswith("pythonw.exe")
    assert windows.gui_python("C:/py/python.exe", exists=lambda p: False) == "pythonw"


def test_kill_process_and_alert_image():
    runs = []
    windows.kill_process(4242, run=lambda args, **kw: runs.append(args))
    assert runs == [["taskkill", "/PID", "4242", "/F"]]
    assert windows.is_alert_image("powershell.exe") and not windows.is_alert_image("python.exe")


def test_powershell_alert_command():
    cfg = dict(DEFAULTS, color="#00FF00", headline="HEY", beep=False, darken_minutes=5)
    args = windows.powershell_alert_command("C:/a/blue_alert.ps1", "Direct message: Anna", cfg)
    arg = lambda name: args[args.index(name) + 1]
    assert args[0] == "powershell" and arg("-File") == "C:/a/blue_alert.ps1" and arg("-ColorHex") == "#00FF00"
    assert arg("-DarkenEveryMin") == "5" and "-NoBeep" in args
    assert base64.b64decode(arg("-MessageB64")).decode() == "Direct message: Anna"
    assert base64.b64decode(arg("-HeadB64")).decode() == "HEY"
    assert "-NoBeep" not in windows.powershell_alert_command("s", "x", DEFAULTS)
    assert not windows.ALERT_LAUNCH["creationflags"] & 0x8, "DETACHED_PROCESS makes the alert close at once"


def test_lnk_writer():
    runs = []
    create = windows.lnk_writer("C:/py/pythonw.exe", '"C:/t/teams_watch.py"', "C:/t", "C:/t/bell.ico",
                                run=lambda args, env=None, **kw: runs.append(env))
    create("C:/x/Teams watcher.lnk")
    env = runs[0]
    assert (env["LNK"], env["TGT"], env["ARGS"], env["DIR"], env["ICO"]) == \
        ("C:/x/Teams watcher.lnk", "C:/py/pythonw.exe", '"C:/t/teams_watch.py"', "C:/t", "C:/t/bell.ico")


def test_shell_open():
    opened = []
    windows.shell_open("C:/x.log", startfile=opened.append)
    assert opened == ["C:/x.log"]
