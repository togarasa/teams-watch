"""Settings window (hidden, with a fake controller) and the composition root."""
import os

import pytest

from conftest import make_tk, FakeAlert, FakeAutostart, FakeEvents, FakeMessenger, FakeOpener, FakeSettings, FakeWatcher
from teamswatch import bootstrap
from teamswatch.application.settings_controller import ControllerDeps, SettingsController
from teamswatch.application.watch_service import WatchService
from teamswatch.domain.settings import DEFAULTS
from teamswatch.ui.settings_window import TITLE, SettingsWindow


class Dialogs:
    def __init__(self):
        self.errors, self.infos = [], []

    def showerror(self, title, message):
        self.errors.append(message)

    def showinfo(self, title, message):
        self.infos.append(message)


class ColorDialog:
    def __init__(self, result):
        self.result = result

    def askcolor(self, **kw):
        return self.result


@pytest.fixture
def ui():
    deps = ControllerDeps(settings=FakeSettings({"color": "#123456"}), alert=FakeAlert(), messenger=FakeMessenger(),
                          watcher=FakeWatcher(), autostart=FakeAutostart(),
                          events=FakeEvents([f"2026-12-16 12:00:0{i} id={i}" for i in range(9)]), opener=FakeOpener())
    dialogs = Dialogs()
    window = make_tk(lambda: SettingsWindow(SettingsController(deps), dialogs=dialogs,
                                            color_dialog=ColorDialog(((0, 255, 0), "#00ff00"))))
    window.withdraw()
    window.deps, window.dialogs_ = deps, dialogs
    yield window
    window.destroy()


def test_shows_settings(ui):
    assert ui.title() == TITLE and ui.v["color"].get() == "#123456" and ui.v["alert_direct"].get() is True
    assert set(ui.v) == set(DEFAULTS)                       # every setting has a field


def test_save_ok_and_error(ui):
    ui.v["headline"].set("HALLO")
    assert ui.save() is True and ui.deps.settings.values["headline"] == "HALLO"
    assert "Saved" in ui.status.cget("text")
    ui.v["quiet_from"].set("25:00")
    assert ui.save() is False and "HH:MM" in ui.dialogs_.errors[-1]


@pytest.mark.parametrize("value", ["x", "inf", "1e999"])
def test_text_in_number_field_is_an_error(ui, value):
    ui.v["poll_seconds"].set(value)
    assert ui.save() is False and "number" in ui.dialogs_.errors[-1]


def test_stop_works_with_half_typed_form(ui):
    ui.deps.watcher.pid = 77
    ui.v["poll_seconds"].set("x")
    ui.toggle_watcher()
    assert ui.deps.watcher.stopped == [77] and ui.dialogs_.errors == []


def test_start_with_bad_form_shows_error(ui):
    ui.v["poll_seconds"].set("x")
    ui.toggle_watcher()
    assert ui.deps.watcher.started == 0 and "number" in ui.dialogs_.errors[-1]


def test_stop_failure_is_shown(ui):
    ui.deps.watcher.pid, ui.deps.watcher.stops = 77, False
    ui.toggle_watcher()
    assert "could not be stopped" in ui.dialogs_.errors[-1]


def test_test_alert_while_open_flashes(ui):
    ui.deps.alert.open_at = lambda t: True
    ui.test_alert()
    assert ui.deps.alert.shown == [] and "already open" in ui.status.cget("text")


def test_test_alert(ui):
    ui.test_alert()
    assert len(ui.deps.alert.shown) == 1
    ui.v["color"].set("blue")
    ui.test_alert()
    assert len(ui.deps.alert.shown) == 1 and "colour" in ui.dialogs_.errors[-1]


def test_test_whatsapp_results(ui):
    ui.test_whatsapp()                                      # no phone/key
    assert ui.dialogs_.errors[-1] == "phone number or API key missing"
    ui.v["wa_phone"].set("+493023125000")
    ui.v["wa_apikey"].set("k")
    ui.test_whatsapp()
    assert ui.dialogs_.infos == ["Message queued"]
    ui.v["color"].set("x")
    ui.test_whatsapp()                                      # invalid settings: nothing sent
    assert len(ui.deps.messenger.sent) == 1


def test_toggle_watcher_and_status(ui):
    ui.toggle_watcher()
    assert ui.deps.watcher.started == 1
    ui.deps.watcher.pid = 77
    ui.refresh_status()
    assert "running (pid 77)" in ui.status.cget("text") and ui.run_btn.cget("text") == "Stop watcher"
    ui.toggle_watcher()
    assert ui.deps.watcher.stopped == [77]
    ui.deps.watcher.pid = None
    ui.refresh_status()
    assert ui.status.cget("text") == "Watcher stopped" and ui.run_btn.cget("text") == "Start watcher"


def test_autostart_toggle(ui):
    ui.autostart.set(True)
    ui.toggle_autostart()
    assert ui.deps.autostart.on and "on" in ui.status.cget("text")
    ui.autostart.set(False)
    ui.toggle_autostart()
    assert not ui.deps.autostart.on and "off" in ui.status.cget("text")


def test_pick_color_and_cancel(ui):
    ui.pick_color()
    assert ui.v["color"].get() == "#00FF00" and ui.swatch.cget("bg") == "#00ff00"
    ui.color_dialog = ColorDialog((None, None))
    ui.pick_color()
    assert ui.v["color"].get() == "#00FF00"


def test_recent_list(ui):
    lines = ui.recent.get("1.0", "end").strip().splitlines()
    assert len(lines) == 7 and lines[-1].endswith("id=8")
    ui.deps.events.lines = []
    ui.refresh()
    assert ui.recent.get("1.0", "end").strip() == "(none yet)"


def test_links_open(ui):
    ui.controller.open_log()
    ui.controller.open_whatsapp_help()
    assert len(ui.deps.opener.opened) == 2


# ================================================================== bootstrap
def paths(tmp_path):
    return bootstrap.Paths(home=str(tmp_path), temp=str(tmp_path / "tmp"))


def test_paths(tmp_path):
    p = paths(tmp_path)
    assert p.config == os.path.join(str(tmp_path), "config.json") and p.alert_py.endswith("teams_alert.py")
    assert p.work_dir("wpn") == os.path.join(str(tmp_path / "tmp"), "teams_watch_wpn")
    default = bootstrap.Paths()                  # works whatever the checkout folder is called
    assert os.path.isfile(os.path.join(default.home, "teams_watch.py")) and default.temp


@pytest.mark.parametrize("platform", ["windows", "macos", "linux"])
def test_builders_wire_every_platform(tmp_path, platform):
    service = bootstrap.build_watch_service(paths(tmp_path), platform)
    assert isinstance(service, WatchService) and service.d.settings.path == paths(tmp_path).config
    assert bootstrap.build_controller(paths(tmp_path), platform).load() == DEFAULTS


def test_adapters_use_the_linux_app_words_setting(tmp_path):
    (tmp_path / "config.json").write_text('{"teams_app_words": "my-teams, x"}', encoding="utf-8")
    assert bootstrap.adapters(paths(tmp_path), "linux").source.app_words == ["my-teams", "x"]
    assert bootstrap.main_platform_name() in ("windows", "macos", "linux")


class FakeWatcherProcess:
    def __init__(self, claims=True):
        self.claims, self.released = claims, 0

    def claim(self):
        return self.claims

    def running_pid(self):
        return 999999

    def release(self):
        self.released += 1


def fake_adapters(monkeypatch, watcher, desktop=None, screens=()):
    class A:
        pass
    a = A()
    a.watcher, a.desktop, a.displays = watcher, desktop, lambda: list(screens)
    monkeypatch.setattr(bootstrap, "adapters", lambda p, platform=None: a)
    return a


def test_run_watcher_claims_and_releases(tmp_path, monkeypatch):
    watcher, ran, exits = FakeWatcherProcess(), [], []
    fake_adapters(monkeypatch, watcher)
    monkeypatch.setattr(bootstrap, "build_watch_service",
                        lambda p, platform=None: type("S", (), {"run": lambda self, polls: ran.append(polls), "close": lambda self: None})())
    assert bootstrap.run_watcher(paths(tmp_path), polls=2, register_exit=exits.append) is True
    assert ran == [2] and len(exits) == 2       # release the pid file + close the source
    exits[0]()
    assert watcher.released == 1


def test_second_watcher_exits(tmp_path, monkeypatch):
    fake_adapters(monkeypatch, FakeWatcherProcess(claims=False))
    assert bootstrap.run_watcher(paths(tmp_path), register_exit=lambda f: pytest.fail("no exit hook")) is False


def test_run_watcher_real_claim(tmp_path, monkeypatch):
    monkeypatch.setattr(bootstrap, "build_watch_service",
                        lambda p, platform=None: type("S", (), {"run": lambda self, polls: None, "close": lambda self: None})())
    exits = []
    assert bootstrap.run_watcher(paths(tmp_path), register_exit=exits.append) is True
    assert (tmp_path / "teams_watch.pid").read_text() == str(os.getpid())
    exits[0]()
    assert not (tmp_path / "teams_watch.pid").exists()


class FakeWindow:
    def __init__(self, controller):
        self.controller, self.scheduled, self.looped = controller, [], False

    def after(self, ms, fn):
        self.scheduled.append(fn)

    def mainloop(self):
        self.looped = True


def test_run_gui(tmp_path):
    window = bootstrap.run_gui(["x", "--start"], paths=paths(tmp_path), window_class=FakeWindow)
    assert window.looped and window.scheduled == [window.controller.start_watcher_if_stopped]
    window = bootstrap.run_gui(["x"], paths=paths(tmp_path), window_class=FakeWindow, mainloop=False)
    assert window.scheduled == [] and not window.looped


def test_run_gui_desktop_shortcut(tmp_path, monkeypatch):
    made = []
    desktop = type("D", (), {"path": "/x/Teams watcher", "enable": lambda self: made.append(1)})()
    fake_adapters(monkeypatch, FakeWatcherProcess(), desktop=desktop)
    assert bootstrap.run_gui(["x", "--desktop-shortcut"], paths=paths(tmp_path)) is None and made == [1]


def test_run_gui_default_window(tmp_path):
    window = bootstrap.run_gui([], paths=paths(tmp_path), mainloop=False)
    try:
        assert isinstance(window, SettingsWindow)
    finally:
        window.destroy()


# ================================================================== tkinter alert (macOS / Linux)
def test_alert_arguments():
    args = bootstrap.alert_arguments(["--message-b64", "SGk=", "--color", "#112233", "--no-beep",
                                      "--darken-minutes", "2.5", "--auto-close-ms", "10"])
    assert (args.message_b64, args.color, args.no_beep, args.darken_minutes, args.auto_close_ms) == \
        ("SGk=", "#112233", True, 2.5, 10)
    assert bootstrap.alert_arguments([]).head_b64 == ""


def test_run_alert_creates_marker_and_window(tmp_path, monkeypatch):
    import tkinter as tk
    fake_adapters(monkeypatch, FakeWatcherProcess(), screens=[(0, 0, 300, 200), (300, 0, 300, 200)])
    root = make_tk()
    root.withdraw()
    window = bootstrap.run_alert(["--message-b64", "SGk=", "--no-beep"], paths=paths(tmp_path),
                                 root_factory=lambda: root, mainloop=False)
    try:
        markers = os.listdir(tmp_path / "alerts")
        assert len(markers) == 1 and markers[0].endswith(f"_{os.getpid()}.alert")
        assert len(window.views) == 2 and window.views[0][1][1].cget("text") == "Hi"
        assert window.views[0][1][0].cget("text") == "NEW TEAMS MESSAGE"
    finally:
        window.close()
    assert os.listdir(tmp_path / "alerts") == []                      # closing removes the marker


def test_run_alert_mainloop_removes_marker_at_the_end(tmp_path, monkeypatch):
    import tkinter as tk
    fake_adapters(monkeypatch, FakeWatcherProcess(), screens=[(0, 0, 200, 100)])
    root = make_tk()
    root.withdraw()
    seen = []
    root.mainloop = lambda: seen.append(os.listdir(tmp_path / "alerts"))   # returns at once
    window = bootstrap.run_alert(["--no-beep"], paths=paths(tmp_path), root_factory=lambda: root)
    assert len(seen[0]) == 1 and os.listdir(tmp_path / "alerts") == []
    window.close()


def test_watcher_crash_is_written_to_the_crash_log(tmp_path, monkeypatch):
    def boom(self, polls):
        raise RuntimeError("something broke")
    monkeypatch.setattr(bootstrap, "build_watch_service", lambda p, platform=None: type("S", (), {"run": boom, "close": lambda self: None})())
    with pytest.raises(RuntimeError):
        bootstrap.run_watcher(paths(tmp_path), register_exit=lambda f: None)
    text = (tmp_path / "teams_watch_crash.log").read_text(encoding="utf-8")
    assert "RuntimeError: something broke" in text and "Traceback" in text


def test_keyboard_interrupt_is_not_a_crash(tmp_path, monkeypatch):
    def stop(self, polls):
        raise KeyboardInterrupt
    monkeypatch.setattr(bootstrap, "build_watch_service", lambda p, platform=None: type("S", (), {"run": stop, "close": lambda self: None})())
    with pytest.raises(KeyboardInterrupt):
        bootstrap.run_watcher(paths(tmp_path), register_exit=lambda f: None)
    assert (tmp_path / "teams_watch_crash.log").read_text(encoding="utf-8") == ""


def test_term_handler_turns_sigterm_into_a_normal_exit():
    installed = []
    handler = bootstrap.install_term_handler(lambda sig, fn: installed.append((sig, fn)))
    assert installed and installed[0][1] is handler
    with pytest.raises(SystemExit):
        handler(15, None)

    def refuse(sig, fn):
        raise ValueError("signal only works in main thread")
    bootstrap.install_term_handler(refuse)              # ignored, never fatal


def test_env_override_reaches_the_platform(tmp_path):
    a = bootstrap.adapters(paths(tmp_path), "linux", env={"HOME": str(tmp_path / "demo")})
    assert a.autostart.path.startswith(str(tmp_path / "demo"))



def test_alert_marker_dir_from_the_command_line(tmp_path, monkeypatch):
    import tkinter as tk
    fake_adapters(monkeypatch, FakeWatcherProcess(), screens=[(0, 0, 200, 100)])
    root = make_tk()
    root.withdraw()
    window = bootstrap.run_alert(["--marker-dir", str(tmp_path / "elsewhere"), "--no-beep"], paths=paths(tmp_path),
                                 root_factory=lambda: root, mainloop=False)
    try:
        assert len(os.listdir(tmp_path / "elsewhere")) == 1 and not (tmp_path / "alerts").exists()
    finally:
        window.close()


class StoppableWatcher(FakeWatcherProcess):
    def __init__(self, pid, stops=True):
        super().__init__()
        self.pid, self.stops, self.stopped = pid, stops, []

    def running_pid(self):
        return self.pid

    def stop(self, pid):
        self.stopped.append(pid)
        return self.stops


@pytest.mark.parametrize("pid,stops,result", [(None, True, True), (77, True, True), (77, False, False)])
def test_stop_from_the_command_line(tmp_path, monkeypatch, capsys, pid, stops, result):
    watcher = StoppableWatcher(pid, stops)
    fake_adapters(monkeypatch, watcher)
    assert bootstrap.run_watcher(paths(tmp_path), argv=["--stop"]) is result
    assert watcher.stopped == ([pid] if pid else [])
    assert ("not running" if pid is None else ("stopped" if stops else "could not")) in capsys.readouterr().out


def test_set_icon_tolerates_missing_files(tmp_path):
    calls = []
    window = type("W", (), {"iconphoto": lambda self, *a: calls.append(a)})()
    bootstrap.set_icon(window, str(tmp_path / "missing.png"))       # PhotoImage fails -> ignored
    assert calls == []


def test_make_tk_retries_once():
    import tkinter as tk
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise tk.TclError("Can't find a usable tk.tcl")
        return "root"
    assert make_tk(flaky) == "root" and len(calls) == 2


def test_send_test_does_not_reenter_the_event_loop(ui, monkeypatch):
    monkeypatch.setattr(ui, "update", lambda: pytest.fail("update() inside a handler hangs on macOS"))
    ui.test_whatsapp()
