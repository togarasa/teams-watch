"""macOS and Linux adapters and the platform wiring. Everything OS-specific is injected (fake ps, dbus-monitor,
lsappinfo, xdotool, xrandr, CoreGraphics, Notification Center DB), so these tests run on every OS.
The few real-system checks at the end run only on macOS / Linux (e.g. in GitHub Actions)."""
import io
import os
import plistlib
import sqlite3
import sys
import time

import pytest

from teamswatch.bootstrap import Paths
from teamswatch.infrastructure import linux, macos, platforms, posix

# ================================================================== posix (ps)
def ps(answers):
    """fake ps_run: answers {"comm=": "...", "lstart=": "..."}"""
    return lambda args: answers.get(args[-1], "")


def test_process_image_and_start_time():
    run = ps({"comm=": "/usr/local/bin/Python3\n", "lstart=": "Wed Dec 16 14:00:01 2026\n"})
    assert posix.process_image(4242, run) == "python3"
    started = posix.process_start_time(4242, run)
    assert time.localtime(started)[:6] == (2026, 12, 16, 14, 0, 1)


@pytest.mark.parametrize("pid", ["junk", None, 0, -5, 2 ** 40])
def test_invalid_pids(pid):
    assert posix.process_image(pid, ps({"comm=": "x"})) is None
    assert posix.process_start_time(pid, ps({"lstart=": "Wed Dec 16 14:00:01 2026"})) is None


def test_gone_process_and_odd_output():
    assert posix.process_image(4242, ps({})) is None
    assert posix.process_start_time(4242, ps({"lstart=": "garbage"})) is None
    assert posix.process_start_time(4242, ps({"lstart=": "Wed Dec  6 04:00:01 2026"})) is not None   # double space


def test_kill_process():
    sent = []
    posix.kill_process(4242, kill=lambda pid, sig: sent.append((pid, sig)))
    assert sent and sent[0][0] == 4242

    def gone(pid, sig):
        raise ProcessLookupError
    posix.kill_process(4242, kill=gone)          # already gone: fine
    posix.kill_process("junk", kill=gone)


def test_ps_run_handles_missing_ps(monkeypatch):
    def boom(*a, **kw):
        raise FileNotFoundError("ps")
    monkeypatch.setattr(posix.subprocess, "run", boom)
    assert posix.ps_run(["-p", "1"]) == ""

    class Failed:
        returncode, stdout = 1, "x"
    monkeypatch.setattr(posix.subprocess, "run", lambda *a, **kw: Failed())
    assert posix.ps_run(["-p", "1"]) == ""


def test_run_detached(monkeypatch):
    started = []
    monkeypatch.setattr(posix.subprocess, "Popen", lambda args, **kw: started.append((args, kw)))
    posix.run_detached(["xdg-open", "x"])
    assert started[0][0] == ["xdg-open", "x"] and started[0][1]["start_new_session"] is True


# ================================================================== Linux: dbus-monitor
DBUS_OUTPUT = '''signal time=1.0 sender=org.freedesktop.DBus -> destination=:1.9 serial=2 path=/org/freedesktop/DBus; interface=org.freedesktop.DBus; member=NameAcquired
   string ":1.9"
method call time=2.0 sender=:1.42 -> destination=:1.7 serial=7 path=/org/freedesktop/Notifications; interface=org.freedesktop.Notifications; member=Notify
   string "teams-for-linux"
   uint32 0
   string "/opt/teams/icon.png"
   string "Anna Example"
   string "hi, kurze Frage"
   array [
   ]
   array [
      dict entry(
         string "urgency"
         variant             byte 1
      )
   ]
   int32 -1
method call time=3.0 sender=:1.50 -> destination=:1.7 serial=9 path=/org/freedesktop/Notifications; interface=org.freedesktop.Notifications; member=Notify
   string "Google Chrome"
   uint32 0
   string ""
   string "Bob mentioned you"
   string "<a href="https://teams.microsoft.com/">teams.microsoft.com</a>

line two"
   array [
   ]
method call time=4.0 sender=:1.51 -> destination=:1.7 serial=10 path=/org/freedesktop/Notifications; interface=org.freedesktop.Notifications; member=Notify
   string "Thunderbird"
   uint32 0
   string ""
   string "New mail"
   string "Meeting tomorrow"
method call time=5.0 sender=:1.51 -> destination=:1.7 serial=11 path=/org/freedesktop/Notifications; interface=org.freedesktop.Notifications; member=GetServerInformation
'''


def test_parse_notify_calls():
    calls = linux.parse_notify_calls(io.StringIO(DBUS_OUTPUT))
    assert calls[0] == ("teams-for-linux", "Anna Example", "hi, kurze Frage")
    assert calls[1][0] == "Google Chrome" and calls[1][1] == "Bob mentioned you"
    assert calls[1][2].endswith("line two") and "teams.microsoft.com" in calls[1][2]
    assert calls[2] == ("Thunderbird", "New mail", "Meeting tomorrow") and len(calls) == 3


def test_parse_ignores_incomplete_calls():
    text = "method call time=1 member=Notify\n   string \"only one\"\n"
    assert linux.parse_notify_calls(io.StringIO(text)) == []


WORDS = ["teams-for-linux", "microsoft teams", "teams.microsoft.com"]


@pytest.mark.parametrize("call,teams", [(("teams-for-linux", "A", "b"), True), (("Google Chrome", "Bob", "teams.microsoft.com"), True),
                                        (("Thunderbird", "New mail", "x"), False), (("Microsoft Teams", "", ""), True)])
def test_is_teams(call, teams):
    assert linux.is_teams(*call, WORDS) is teams


class FakeProcess:
    def __init__(self, text, stderr=""):
        self.stdout, self.stderr, self.terminated = io.StringIO(text), io.StringIO(stderr), False

    def terminate(self):
        self.terminated = True


def test_dbus_source_reads_teams_notifications():
    now = {"t": 1000.0}
    source = linux.DbusNotificationSource(WORDS, popen=lambda *a, **kw: FakeProcess(DBUS_OUTPUT), clock=lambda: now["t"])
    source.start()
    source.thread.join(5)
    with pytest.raises(RuntimeError, match="stopped"):      # the fake stream ended: reported, never silent
        source.read()
    source.error = None
    snapshot = source.read()
    assert snapshot.badge is None and [t.id for t in snapshot.toasts] == [1, 2]
    assert snapshot.toasts[0].text == "Anna Example - hi, kurze Frage" and snapshot.toasts[0].link is None
    now["t"] += linux.KEEP_SECONDS + 1
    assert source.read().toasts == ()                    # old ones are dropped


def test_dbus_source_without_dbus_monitor():
    def missing(*a, **kw):
        raise FileNotFoundError("dbus-monitor")
    source = linux.DbusNotificationSource(WORDS, popen=missing)
    with pytest.raises(RuntimeError, match="not available"):
        source.read()


def test_dbus_source_starts_lazily_on_first_read():
    started = []
    source = linux.DbusNotificationSource(WORDS, popen=lambda *a, **kw: started.append(a) or FakeProcess(""))
    assert started == [] and source.thread is None          # constructing starts nothing
    try:
        source.read()                                        # may already see the (empty) stream end
    except RuntimeError:
        pass
    assert started == [(linux.MONITOR_COMMAND,)]
    source.thread.join(5)
    with pytest.raises(RuntimeError, match="stopped"):
        source.read()


def test_x11_foreground_and_displays():
    assert linux.X11Foreground(lambda args: "Chat | Microsoft Teams - Google Chrome").teams_in_front() is True
    assert linux.X11Foreground(lambda args: "Terminal").teams_in_front() is False
    assert linux.X11Foreground(lambda args: "").teams_in_front() is False            # Wayland / no xdotool
    out = "Monitors: 2\n 0: +*eDP-1 1920/344x1080/194+0+0  eDP-1\n 1: +HDMI-1 2560/597x1440/336+1920+-200  HDMI-1\n"
    assert linux.displays(lambda args: out) == [(0, 0, 1920, 1080), (1920, -200, 2560, 1440)]
    assert linux.displays(lambda args: "") == []


def test_linux_run_text(monkeypatch):
    class Ok:
        returncode, stdout = 0, "hello"
    assert linux.run_text(["x"], run=lambda *a, **kw: Ok()) == "hello"

    def boom(*a, **kw):
        raise FileNotFoundError
    assert linux.run_text(["x"], run=boom) == ""


def test_linux_folders_and_desktop_entry(tmp_path):
    assert linux.autostart_folder({"HOME": "/home/a"}) == os.path.join("/home/a", ".config", "autostart")
    assert linux.autostart_folder({"XDG_CONFIG_HOME": "/cfg"}) == os.path.join("/cfg", "autostart")
    assert linux.desktop_folder({"HOME": "/home/a"}, run=lambda args: "/home/a/Schreibtisch\n") == "/home/a/Schreibtisch"
    assert linux.desktop_folder({"HOME": "/home/a"}, run=lambda args: "") == os.path.join("/home/a", "Desktop")
    path = tmp_path / "teams-watcher.desktop"
    linux.desktop_entry_writer("Teams watcher", ["/usr/bin/python3", "/t/my app.py", "--start"], "/t", "/t/bell.png")(str(path))
    text = path.read_text(encoding="utf-8")
    assert 'Exec="/usr/bin/python3" "/t/my app.py" "--start"' in text and "Icon=/t/bell.png" in text
    assert linux.xdg_open_command() == "xdg-open"


# ================================================================== macOS: Notification Center
def plist(title="", subtitle="", body="", thread=None, nested=True):
    req = {k: v for k, v in (("titl", title), ("subt", subtitle), ("body", body), ("thre", thread)) if v}
    return plistlib.dumps({"app": "com.microsoft.teams2", "req": req} if nested else req, fmt=plistlib.FMT_BINARY)


def make_nc_db(path, records):
    con = sqlite3.connect(path)
    con.execute("create table app (app_id integer primary key, identifier text)")
    con.execute("create table record (app_id integer, data blob, delivered_date real)")
    con.execute("insert into app values (1, 'com.microsoft.teams2'), (2, 'com.apple.iCal')")
    for app_id, blob in records:
        con.execute("insert into record values (?, ?, 0)", (app_id, blob))
    con.commit()
    con.close()


def test_parse_record():
    assert macos.parse_record(plist("Anna", "", "hi")) == ("Anna - hi", None)
    assert macos.parse_record(plist("Anna", "Chat", "hi", "19:a_b@unq.gbl.spaces")) == \
        ("Anna - Chat - hi", "19:a_b@unq.gbl.spaces")
    assert macos.parse_record(plist("Anna", body="hi", thread="some-uuid"))[1] is None   # not a chat id
    assert macos.parse_record(plist("Anna", body="hi", nested=False)) == ("Anna - hi", None)
    assert macos.parse_record(b"not a plist") == ("", None)
    assert macos.parse_record(plistlib.dumps(["a", "list"], fmt=plistlib.FMT_BINARY)) == ("", None)
    assert macos.parse_record(plistlib.dumps({"req": "x"}, fmt=plistlib.FMT_BINARY)) == ("", None)


def test_mac_db_reads_only_teams(tmp_path):
    make_nc_db(tmp_path / "db", [(1, plist("Anna", body="hi")), (2, plist("Calendar", body="Meeting in 5")),
                                 (1, plist("Bob mentioned you", thread="19:abc@thread.v2")), (1, None)])
    source = macos.MacNotificationDb([str(tmp_path / "missing"), str(tmp_path / "db")], str(tmp_path / "copy"))
    snapshot = source.read()
    assert [t.text for t in snapshot.toasts] == ["Anna - hi", "Bob mentioned you", ""]
    assert snapshot.toasts[1].link == "19:abc@thread.v2" and snapshot.badge is None
    assert os.listdir(tmp_path / "copy") == []               # copy deleted (privacy)


def test_mac_db_missing_or_empty_decoy(tmp_path):
    (tmp_path / "db").write_bytes(b"")                        # 0-byte decoy (docs/research.md)
    with pytest.raises(FileNotFoundError, match="Full Disk Access"):
        macos.MacNotificationDb([str(tmp_path / "db")], str(tmp_path / "copy")).read()


def test_mac_paths():
    paths = macos.database_candidates("/Users/a", "/var/folders/xy/T/../0/")
    assert paths[0].endswith(os.path.join("group.com.apple.usernoted", "db2", "db")) and len(paths) == 2
    assert macos.database_candidates("/Users/a", "") == paths[:1]
    assert macos.launch_agents_folder("/Users/a") == os.path.join("/Users/a", "Library", "LaunchAgents")

    class Out:
        stdout = "/var/folders/xy/0/\n"
    assert macos.darwin_user_dir(run=lambda *a, **kw: Out()) == "/var/folders/xy/0/"

    def boom(*a, **kw):
        raise FileNotFoundError("getconf")
    assert macos.darwin_user_dir(run=boom) == ""


def test_mac_foreground():
    answers = {("lsappinfo", "front"): "ASN:0x0-0x1d01d:\n",
               ("lsappinfo", "info", "-only", "bundleid", "ASN:0x0-0x1d01d:"): '"CFBundleIdentifier"="com.microsoft.teams2"'}
    assert macos.MacForeground(lambda args: answers.get(tuple(args), "")).teams_in_front() is True
    answers[("lsappinfo", "info", "-only", "bundleid", "ASN:0x0-0x1d01d:")] = '"CFBundleIdentifier"="com.apple.Safari"'
    assert macos.MacForeground(lambda args: answers.get(tuple(args), "")).teams_in_front() is False
    assert macos.MacForeground(lambda args: "").teams_in_front() is False


def test_mac_run_text():
    class Ok:
        returncode, stdout = 0, "x"

    class Bad:
        returncode, stdout = 1, "x"
    assert macos.run_text(["x"], run=lambda *a, **kw: Ok()) == "x"
    assert macos.run_text(["x"], run=lambda *a, **kw: Bad()) == ""

    def boom(*a, **kw):
        raise OSError
    assert macos.run_text(["x"], run=boom) == ""


class FakeCoreGraphics:
    def __init__(self, bounds, status=0):
        self.bounds, self.status = bounds, status

    def CGGetActiveDisplayList(self, max_displays, ids, count_ptr):
        for i in range(len(self.bounds)):
            ids[i] = i + 1
        count_ptr.contents.value = len(self.bounds)
        return self.status

    def CGDisplayBounds(self, display):
        x, y, w, h = self.bounds[display - 1]
        return macos._Rect(macos._Point(x, y), macos._Size(w, h))


def test_mac_displays():
    cg = FakeCoreGraphics([(0, 0, 1512, 982), (1512, -200, 2560, 1440)])
    assert macos.displays(load=lambda: cg) == [(0, 0, 1512, 982), (1512, -200, 2560, 1440)]
    assert macos.displays(load=lambda: FakeCoreGraphics([(0, 0, 1, 1)], status=1000)) == []

    def missing():
        raise OSError("no CoreGraphics")
    assert macos.displays(load=missing) == []


def test_mac_writers(tmp_path):
    agent = tmp_path / "com.teamswatch.watcher.plist"
    macos.launch_agent_writer(["/usr/bin/python3", "/t/teams_watch.py"], "/t")(str(agent))
    data = plistlib.loads(agent.read_bytes())
    assert data["ProgramArguments"] == ["/usr/bin/python3", "/t/teams_watch.py"] and data["RunAtLoad"] is True
    launcher = tmp_path / "Teams watcher.command"
    macos.command_file_writer(["/usr/bin/python3", "/t/it's.pyw", "--start"], "/t")(str(launcher))
    assert launcher.read_text(encoding="utf-8").startswith("#!/bin/sh\ncd '/t' && exec '/usr/bin/python3' '/t/it'\\''s.pyw'")
    assert macos.open_command() == "open"


# ================================================================== platform wiring
@pytest.mark.parametrize("name,source,front", [("windows", "WpnDatabase", "WindowsForeground"),
                                               ("macos", "MacNotificationDb", "MacForeground"),
                                               ("linux", "DbusNotificationSource", "X11Foreground")])
def test_build_every_platform(tmp_path, name, source, front):
    started = []
    a = platforms.build(name, Paths(home=str(tmp_path), temp=str(tmp_path)), ["teams"],
                        env={"HOME": str(tmp_path), "APPDATA": str(tmp_path), "LOCALAPPDATA": str(tmp_path),
                             "USERPROFILE": str(tmp_path)},
                        python="/py/python3", popen=lambda *a, **kw: started.append(a), darwin_user_dir=lambda: "")
    assert a.name == name and type(a.source).__name__ == source and type(a.foreground).__name__ == front
    assert started == []                                        # building starts nothing
    assert callable(a.displays) and a.watcher.pidfile.endswith("teams_watch.pid")
    a.watcher.start()
    a.alert.show("hi", dict(__import__("teamswatch.domain.settings", fromlist=["x"]).DEFAULTS))
    assert len(started) == 2


def test_detect_and_unknown():
    assert platforms.detect("win32") == "windows" and platforms.detect("darwin") == "macos"
    assert platforms.detect("linux") == "linux" and platforms.detect("freebsd13") == "linux"
    with pytest.raises(ValueError, match="unknown platform"):
        platforms.build("beos", Paths())


# ================================================================== real system (macOS / Linux only)
on_posix = pytest.mark.skipif(sys.platform == "win32", reason="real ps / POSIX")


@on_posix
def test_real_ps_knows_this_process():
    assert posix.process_image(os.getpid()).startswith("python")
    assert abs(posix.process_start_time(os.getpid()) - time.time()) < 3600 * 24


@pytest.mark.skipif(sys.platform != "darwin", reason="real CoreGraphics")
def test_real_mac_displays():
    screens = macos.displays()
    assert screens and all(w > 0 and h > 0 for _, _, w, h in screens)


# ================================================================== regressions (Linux / macOS)
NOTIFY_TEAMS = """method call time=2.0 sender=:1.42 -> destination=:1.7 serial=7 path=/org/freedesktop/Notifications; interface=org.freedesktop.Notifications; member=Notify
   string "teams-for-linux"
   uint32 0
   string ""
   string "Anna Example"
   string "hi"
"""


def test_notification_is_reported_without_waiting_for_the_next_message():   # H1
    stream, seen = linux.NotifyStream(), []
    for line in NOTIFY_TEAMS.splitlines(True):
        seen.append(stream.feed(line))
    assert seen[-1] == ("teams-for-linux", "Anna Example", "hi")          # on the body line itself


class BlockingProcess:
    """stdout that yields one Notify call and then blocks (like a live dbus-monitor)."""
    def __init__(self):
        import threading
        self.release = threading.Event()
        self.stderr, self.terminated = None, False
        lines = NOTIFY_TEAMS.splitlines(True)

        def gen():
            yield from lines
            self.release.wait(10)
        self.stdout = gen()

    def terminate(self):
        self.terminated = True
        self.release.set()


def test_live_stream_shows_the_message_while_dbus_monitor_keeps_running():  # H1
    process = BlockingProcess()
    source = linux.DbusNotificationSource(["teams-for-linux"], popen=lambda *a, **kw: process)
    source.start()
    try:
        deadline = time.time() + 5
        while time.time() < deadline and not source.read().toasts:
            time.sleep(0.02)
        assert [t.text for t in source.read().toasts] == ["Anna Example - hi"]
    finally:
        source.close()
    assert process.terminated


@pytest.mark.parametrize("word", ["signal", "error", "method return", "method call"])
def test_header_words_inside_a_body_are_text(word):                     # M1
    text = NOTIFY_TEAMS.replace('   string "hi"\n', f'   string "first line\n{word} at noon"\n')
    assert linux.parse_notify_calls(text.splitlines(True)) == [("teams-for-linux", "Anna Example", f"first line\n{word} at noon")]


def test_string_ending_in_backslash_is_not_an_escape():                 # low
    text = NOTIFY_TEAMS.replace('string "Anna Example"', 'string "C:\\temp\\"')
    assert linux.parse_notify_calls(text.splitlines(True))[0][1] == "C:\\temp\\"


def test_updates_of_the_same_notification_count_once():                  # low (replaces_id)
    now = {"t": 100.0}
    source = linux.DbusNotificationSource(["teams-for-linux"], clock=lambda: now["t"])
    source._add("teams-for-linux", "Anna", "hi")
    now["t"] += 2
    source._add("teams-for-linux", "Anna", "hi")                         # update within 5 s
    now["t"] += 10
    source._add("teams-for-linux", "Anna", "hi")                         # a new message, same text
    assert len(source.items) == 2


@pytest.mark.parametrize("call,teams", [
    (("Thunderbird", "Reminder", "Microsoft Teams meeting in 5 min"), False),      # M3
    (("Evolution", "Invite", "Join on Microsoft Teams"), False),
    (("Microsoft Teams", "Anna", "hi"), True),
    (("Google Chrome", "Anna", "teams.microsoft.com\n\nhi"), True),
    (("Firefox", "Anna", "teams.cloud.microsoft hi"), True),
])
def test_teams_matching_app_names_vs_web_origins(call, teams):
    words = ["teams-for-linux", "microsoft teams", "teams.microsoft.com", "teams.cloud.microsoft"]
    assert linux.is_teams(*call, words) is teams


def test_stopped_dbus_monitor_is_restarted_and_reported():               # M2
    now, starts = {"t": 0.0}, []

    def popen(*a, **kw):
        starts.append(now["t"])
        return FakeProcess("", stderr="Failed to become monitor: AccessDenied")
    source = linux.DbusNotificationSource(["teams-for-linux"], popen=popen, clock=lambda: now["t"])
    with pytest.raises(RuntimeError):
        source.read()
    source.thread.join(5)
    with pytest.raises(RuntimeError, match="AccessDenied"):
        source.read()                                                    # reason is reported
    now["t"] += linux.RESTART_SECONDS
    with pytest.raises(RuntimeError, match="restarted"):
        source.read()
    assert len(starts) == 2


def test_close_without_process():
    linux.DbusNotificationSource([]).close()

    class Broken:
        def terminate(self):
            raise OSError("gone")
    source = linux.DbusNotificationSource([])
    source.process = Broken()
    source.close()


@pytest.mark.parametrize("argument,quoted", [
    ("/usr/bin/python3", '"/usr/bin/python3"'),
    ("/home/u/100% tools/py", '"/home/u/100%% tools/py"'),
    ('/home/u/say "hi"/x.py', '"/home/u/say \\\\"hi\\\\"/x.py"'),
    ("/home/u/$HOME/`id`/a\\b.py", '"/home/u/\\\\$HOME/\\\\`id\\\\`/a\\\\\\\\b.py"'),
])
def test_desktop_exec_quoting_follows_the_spec(argument, quoted):       # low
    assert linux.exec_quote(argument) == quoted


def test_command_file_quotes_the_folder(tmp_path):                       # low
    launcher = tmp_path / "x.command"
    macos.command_file_writer(["/usr/bin/python3", "g.py"], "/Users/o'brien/tw")(str(launcher))
    assert "cd '/Users/o'\\''brien/tw' && exec" in launcher.read_text(encoding="utf-8")


def test_start_time_of_an_unambiguous_local_time():
    run = ps({"lstart=": "Mon Jun 15 12:00:00 2026"})
    import datetime
    assert posix.process_start_time(1, run) == datetime.datetime(2026, 6, 15, 12, 0, 0).timestamp()
