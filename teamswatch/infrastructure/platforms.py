"""Builds the set of adapters for one operating system ("windows", "macos", "linux").
Only this module and bootstrap.py decide by OS (enforced by tests/test_architecture.py)."""
import os
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable

from . import linux, macos, posix, windows
from .alert_screen import AlertLauncher, python_alert_command
from .notification_db import WpnDatabase
from .processes import ShortcutFile, WatcherProcess, is_python
from .system import Opener, command_opener

NAMES = ("windows", "macos", "linux")


def detect(platform_name=sys.platform):
    if platform_name.startswith("win"):
        return "windows"
    return "macos" if platform_name == "darwin" else "linux"


@dataclass
class PlatformAdapters:
    name: str
    source: object          # ports.NotificationSource
    foreground: object      # ports.Foreground
    alert: object           # ports.AlertScreen
    watcher: object         # ports.WatcherControl (+ claim/release)
    autostart: object       # ports.Autostart
    desktop: object         # desktop launcher (same interface as autostart)
    opener: object          # ports.Opener
    displays: Callable      # () -> [(x, y, w, h)]


def build(name, paths, teams_app_words=(), env=os.environ, python=sys.executable,
          popen=subprocess.Popen, darwin_user_dir=macos.darwin_user_dir):
    """`paths` is bootstrap.Paths. Nothing is started here; constructors only store what they need."""
    if name == "windows":
        return _windows(paths, env, python, popen)
    if name == "macos":
        return _macos(paths, env, python, popen, darwin_user_dir)
    if name == "linux":
        return _linux(paths, env, python, popen, teams_app_words)
    raise ValueError(f"unknown platform {name!r}, expected one of {NAMES}")


def _posix_parts(paths, python, popen):
    alert = AlertLauncher(lambda message, cfg: python_alert_command(python, paths.alert_py, message, cfg,
                                                                    paths.alert_markers),
                          paths.alert_markers, popen, is_python, posix.process_image, posix.process_start_time,
                          posix.DETACHED_LAUNCH)
    watcher = WatcherProcess(paths.pidfile, [python, paths.watcher_script], paths.home, popen, posix.kill_process,
                             posix.process_image, posix.process_start_time, launch_options=posix.DETACHED_LAUNCH)
    return alert, watcher


def _windows(paths, env, python, popen):
    gui_python = windows.gui_python(python)
    alert = AlertLauncher(lambda message, cfg: windows.powershell_alert_command(paths.alert_ps1, message, cfg),
                          paths.alert_markers, popen, windows.is_alert_image, windows.process_image,
                          windows.process_start_time, windows.ALERT_LAUNCH)
    watcher = WatcherProcess(paths.pidfile, [gui_python, paths.watcher_script], paths.home, popen,
                             windows.kill_process, windows.process_image, windows.process_start_time,
                             launch_options=windows.WATCHER_LAUNCH)
    autostart = ShortcutFile(os.path.join(windows.startup_folder(env), "Teams watcher.lnk"),
                             windows.lnk_writer(gui_python, f'"{paths.watcher_script}"', paths.home))
    desktop = ShortcutFile(os.path.join(windows.desktop_folder(env), "Teams watcher.lnk"),
                           windows.lnk_writer(gui_python, f'"{paths.gui_script}" --start', paths.home, paths.icon_ico))
    return PlatformAdapters("windows", WpnDatabase(windows.notification_db(env), paths.work_dir("wpn")),
                            windows.WindowsForeground(), alert, watcher, autostart, desktop,
                            Opener(windows.shell_open), lambda: [])


def _macos(paths, env, python, popen, darwin_user_dir):
    home = env.get("HOME", os.path.expanduser("~"))
    alert, watcher = _posix_parts(paths, python, popen)
    source = macos.MacNotificationDb(macos.database_candidates(home, darwin_user_dir()), paths.work_dir("nc"))
    autostart = ShortcutFile(os.path.join(macos.launch_agents_folder(home), macos.LAUNCH_AGENT_LABEL + ".plist"),
                             macos.launch_agent_writer([python, paths.watcher_script], paths.home))
    desktop = ShortcutFile(os.path.join(home, "Desktop", "Teams watcher.command"),
                           macos.command_file_writer([python, paths.gui_script, "--start"], paths.home))
    return PlatformAdapters("macos", source, macos.MacForeground(), alert, watcher, autostart, desktop,
                            Opener(command_opener(macos.open_command(), posix.run_detached)), macos.displays)


def _linux(paths, env, python, popen, teams_app_words):
    alert, watcher = _posix_parts(paths, python, popen)
    entry = lambda command: linux.desktop_entry_writer("Teams watcher", command, paths.home, paths.icon_png)
    autostart = ShortcutFile(os.path.join(linux.autostart_folder(env), "teams-watcher.desktop"),
                             entry([python, paths.watcher_script]))
    desktop = ShortcutFile(os.path.join(linux.desktop_folder(env), "teams-watcher.desktop"),
                           entry([python, paths.gui_script, "--start"]))
    return PlatformAdapters("linux", linux.DbusNotificationSource(teams_app_words), linux.X11Foreground(), alert,
                            watcher, autostart, desktop,
                            Opener(command_opener(linux.xdg_open_command(), posix.run_detached)), linux.displays)
