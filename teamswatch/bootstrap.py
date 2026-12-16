"""Composition root: the only place that knows file paths and wires real adapters into the use cases.
The OS-specific adapters come from infrastructure/platforms.py (Windows, macOS, Linux)."""
import argparse
import atexit
import base64
import faulthandler
import os
import signal
import sys
import tempfile
import time
import traceback

from .application.settings_controller import ControllerDeps, SettingsController
from .application.watch_service import WatchDeps, WatchService
from .domain.classification import words
from .infrastructure import platforms
from .infrastructure.alert_screen import AlertMarker
from .infrastructure.callmebot import CallMeBotMessenger
from .infrastructure.event_log import FileEventLog
from .infrastructure.settings_store import JsonSettingsStore
from .infrastructure.system import SystemClock, console_log


class Paths:
    """OS-neutral file locations; everything lives next to the tool except the temporary DB copies."""

    def __init__(self, home=None, temp=None):
        self.home = home or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.temp = temp or tempfile.gettempdir()
        here = lambda name: os.path.join(self.home, name)
        self.config, self.pidfile = here("config.json"), here("teams_watch.pid")
        self.crash_log = here("teams_watch_crash.log")
        self.event_log, self.alert_markers = here("teams_watch_payloads.log"), here("alerts")
        self.alert_ps1, self.alert_py = here("blue_alert.ps1"), here("teams_alert.py")
        self.watcher_script, self.gui_script = here("teams_watch.py"), here("teams_watch_gui.pyw")
        self.icon_ico, self.icon_png = here("bell.ico"), os.path.join(self.home, "docs", "media", "bell.png")

    def work_dir(self, name):
        return os.path.join(self.temp, f"teams_watch_{name}")


def adapters(paths, platform=None, env=None):
    """The adapters of the running OS (or of `platform`, for tests). `env` replaces os.environ (demo/tests)."""
    cfg = JsonSettingsStore(paths.config).load()
    extra = {} if env is None else {"env": env}
    return platforms.build(platform or platforms.detect(), paths, words(cfg["teams_app_words"]), **extra)


def build_watch_service(paths, platform=None):
    a = adapters(paths, platform)
    return WatchService(WatchDeps(
        source=a.source, alert=a.alert, messenger=CallMeBotMessenger(), settings=JsonSettingsStore(paths.config),
        foreground=a.foreground, events=FileEventLog(paths.event_log), clock=SystemClock(), log=console_log))


def build_controller(paths, platform=None, env=None):
    a = adapters(paths, platform, env)
    return SettingsController(ControllerDeps(
        settings=JsonSettingsStore(paths.config), alert=a.alert, messenger=CallMeBotMessenger(), watcher=a.watcher,
        autostart=a.autostart, events=FileEventLog(paths.event_log), opener=a.opener))


def stop_watcher(paths=None, platform=None):
    """`teams_watch.py --stop`: stops the watcher only if the pid really is the watcher."""
    process = adapters(paths or Paths(), platform).watcher
    pid = process.running_pid()
    if not pid:
        console_log("watcher is not running")
        return True
    stopped = process.stop(pid)
    console_log(f"watcher (pid {pid}) " + ("stopped" if stopped else "could not be stopped"))
    return stopped


def run_watcher(paths=None, polls=None, register_exit=atexit.register, platform=None, argv=()):
    """Entry point of teams_watch.py. A second watcher exits at once. '--stop' stops the running one."""
    if "--stop" in argv:
        return stop_watcher(paths, platform)
    paths = paths or Paths()
    process = adapters(paths, platform).watcher
    if not process.claim():
        console_log(f"watcher already running (pid {process.running_pid()}), exiting")
        return False
    register_exit(process.release)
    service = build_watch_service(paths, platform)
    register_exit(service.close)                                        # e.g. stops dbus-monitor
    install_term_handler()
    with open(paths.crash_log, "a", encoding="utf-8") as crash_log:   # the watcher has no console
        faulthandler.enable(crash_log)                                 # hard crashes (segfault, ...)
        try:
            service.run(polls=polls)
        except BaseException as error:
            if not isinstance(error, KeyboardInterrupt):
                crash_log.write(time.strftime("%Y-%m-%d %H:%M:%S ") + traceback.format_exc() + "\n")
            raise
        finally:
            faulthandler.disable()
    return True


def run_gui(argv, paths=None, window_class=None, mainloop=True, platform=None, env=None):
    """Entry point of teams_watch_gui.pyw. '--start' (desktop launcher) also starts the watcher;
    '--desktop-shortcut' only creates the desktop launcher and exits."""
    paths = paths or Paths()
    if "--desktop-shortcut" in argv:
        desktop = adapters(paths, platform).desktop
        desktop.enable()
        console_log("desktop launcher:", desktop.path)
        return None
    if window_class is None:
        from .ui.settings_window import SettingsWindow as window_class
    controller = build_controller(paths, platform, env)
    window = window_class(controller)
    set_icon(window, paths.icon_png)
    if "--start" in argv:
        window.after(300, controller.start_watcher_if_stopped)
    if mainloop:
        window.mainloop()
    return window


def install_term_handler(set_handler=signal.signal):
    """SIGTERM (Stop button on macOS/Linux, logout) becomes a normal exit, so exit hooks run."""
    def exit_now(signum, frame):
        raise SystemExit(0)
    try:
        set_handler(signal.SIGTERM, exit_now)
    except (ValueError, OSError, AttributeError):   # not in the main thread / not supported
        pass
    return exit_now


def set_icon(window, png):
    """The bell as window icon; a missing file or a window without icon support is fine."""
    try:
        import tkinter as tk
        window.iconphoto(True, tk.PhotoImage(file=png))
    except Exception:
        pass


def alert_arguments(argv):
    parser = argparse.ArgumentParser(prog="teams_alert.py", description="full-screen Teams alert")
    parser.add_argument("--marker-dir", default="")
    parser.add_argument("--message-b64", default="")
    parser.add_argument("--head-b64", default="")
    parser.add_argument("--color", default="#005AFF")
    parser.add_argument("--darken-minutes", type=float, default=3.0)
    parser.add_argument("--no-beep", action="store_true")
    parser.add_argument("--auto-close-ms", type=int, default=0)
    return parser.parse_args(argv)


def run_alert(argv, paths=None, platform=None, root_factory=None, mainloop=True):
    """Entry point of teams_alert.py (macOS / Linux): the alert window, with its marker file."""
    import tkinter as tk
    from .ui.alert_window import AlertWindow
    args = alert_arguments(argv)
    decode = lambda value, default: base64.b64decode(value).decode("utf-8") if value else default
    paths = paths or Paths()
    marker = AlertMarker(args.marker_dir or paths.alert_markers, os.getpid(), int(time.time() * 1000))
    marker.create()
    try:
        root = (root_factory or tk.Tk)()
        window = AlertWindow(root, adapters(paths, platform).displays(),
                             decode(args.message_b64, "You have a new message in Microsoft Teams."),
                             decode(args.head_b64, "NEW TEAMS MESSAGE"), args.color, args.darken_minutes,
                             not args.no_beep, marker.remove)
        window.show(args.auto_close_ms)
        if mainloop:
            root.mainloop()
        return window
    finally:
        if mainloop:
            marker.remove()


def main_platform_name():
    return platforms.detect(sys.platform)
