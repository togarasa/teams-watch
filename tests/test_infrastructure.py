"""Infrastructure adapters, against temp files, fake DBs and injected process/HTTP functions."""
import base64
import io
import json
import os
import sqlite3
import sys

import pytest

from conftest import DEAD_PID, DIRECT, GROUP, make_wpn_db, toast
from teamswatch.domain.settings import DEFAULTS
from teamswatch.infrastructure.alert_screen import AlertLauncher, AlertMarker, python_alert_command, remove_quietly
from teamswatch.infrastructure.callmebot import CallMeBotMessenger
from teamswatch.infrastructure.event_log import FileEventLog
from teamswatch.infrastructure.notification_db import WpnDatabase, decode
from teamswatch.infrastructure.processes import ShortcutFile, WatcherProcess, is_python
from teamswatch.infrastructure.settings_store import JsonSettingsStore
from teamswatch.infrastructure.system import Opener, SystemClock, command_opener, console_log


# ================================================================== notification DB
def db(tmp_path, **kw):
    make_wpn_db(tmp_path / "wpn.db", **kw)
    return WpnDatabase(str(tmp_path / "wpn.db"), str(tmp_path / "copy"))


def test_reads_teams_toasts_and_badge_only(tmp_path):
    snapshot = db(tmp_path, toasts=[(1, DIRECT), (2, GROUP)], badge=3,
                  other_app=[(3, "<toast><text>Outlook: meeting in 5 min</text></toast>")]).read()
    assert snapshot.badge == 3 and [t.id for t in snapshot.toasts] == [1, 2]
    assert snapshot.toasts[0].text == "Anna - hi & hello" and snapshot.toasts[0].payload == DIRECT


def test_no_badge_and_badge_without_number(tmp_path):
    assert db(tmp_path, toasts=[(1, DIRECT)]).read().badge is None
    make_wpn_db(tmp_path / "b.db", raw_rows=[(5, 1, "badge", b'<badge value="attention"/>')])
    assert WpnDatabase(str(tmp_path / "b.db"), str(tmp_path / "c2")).read().badge is None


def test_invalid_utf8_payload_does_not_break_reading(tmp_path):
    source = db(tmp_path, toasts=[(1, DIRECT)], raw_rows=[(2, 1, "toast", b"<toast><text>caf\xe9 \xff</text></toast>")])
    snapshot = source.read()
    assert [t.id for t in snapshot.toasts] == [1, 2] and "caf" in snapshot.toasts[1].text


def test_missing_db_raises_so_the_service_can_retry(tmp_path):
    with pytest.raises(FileNotFoundError):
        WpnDatabase(str(tmp_path / "none.db"), str(tmp_path / "copy")).read()


def test_wal_files_copied_and_stale_ones_removed(tmp_path):
    from teamswatch.infrastructure.notification_db import CopiedSqlite
    make_wpn_db(tmp_path / "wpn.db", toasts=[(1, DIRECT)])
    (tmp_path / "wpn.db-wal").write_bytes(b"")
    db = CopiedSqlite(str(tmp_path / "wpn.db"), str(tmp_path / "copy"), "wpn.db")
    target = db._copy()
    assert os.path.exists(target + "-wal")                   # the -wal copy exists while reading
    (tmp_path / "copy" / "wpn.db-shm").write_bytes(b"old")   # a stale copy from a crashed run
    db._copy()
    assert not (tmp_path / "copy" / "wpn.db-shm").exists()
    os.remove(tmp_path / "wpn.db-wal")
    db._copy()
    assert not (tmp_path / "copy" / "wpn.db-wal").exists()


def test_db_copy_is_deleted_after_each_read(tmp_path):
    source = db(tmp_path, toasts=[(1, DIRECT)], badge=1)
    (tmp_path / "wpn.db-wal").write_bytes(b"")
    source.read()
    assert os.listdir(tmp_path / "copy") == []


def test_db_copy_deleted_even_when_reading_fails(tmp_path):
    (tmp_path / "wpn.db").write_bytes(b"not a database")
    source = WpnDatabase(str(tmp_path / "wpn.db"), str(tmp_path / "copy"))
    with pytest.raises(sqlite3.DatabaseError):
        source.read()
    assert os.listdir(tmp_path / "copy") == []


def test_decode():
    assert decode(None) == "" and decode("a") == "a" and decode(memoryview(b"b")) == "b" and decode(5) == "5"



# ================================================================== alert launcher (OS-neutral)
def alert_screen(tmp_path, image="powershell.exe", started=0.0):
    launched = []
    screen = AlertLauncher(lambda message, cfg: ["alert", message, cfg["color"]], str(tmp_path / "alerts"),
                           lambda args, **kw: launched.append((args, kw)),
                           lambda img: img in ("powershell.exe", "python3"),
                           lambda pid: image if pid != DEAD_PID else None, lambda pid: started,
                           launch_options={"flag": 1})
    return screen, launched


def test_show_runs_the_injected_command(tmp_path):
    screen, launched = alert_screen(tmp_path)
    screen.show("Direct message: Anna", dict(DEFAULTS, color="#00FF00"))
    assert launched == [(["alert", "Direct message: Anna", "#00FF00"], {"flag": 1})]


def test_python_alert_command():
    args = python_alert_command("/usr/bin/python3", "/t/teams_alert.py", "Anna",
                                dict(DEFAULTS, headline="HEY", color="#112233", darken_minutes=5, beep=False), "/t/alerts")
    arg = lambda name: args[args.index(name) + 1]
    assert args[:2] == ["/usr/bin/python3", "/t/teams_alert.py"] and arg("--color") == "#112233"
    assert base64.b64decode(arg("--message-b64")).decode() == "Anna" and arg("--darken-minutes") == "5"
    assert base64.b64decode(arg("--head-b64")).decode() == "HEY" and "--no-beep" in args
    assert arg("--marker-dir") == "/t/alerts"
    assert "--no-beep" not in python_alert_command("p", "s", "x", DEFAULTS, "m")


def test_is_open_markers(tmp_path):
    screen, _ = alert_screen(tmp_path)
    assert screen.is_open() is False                       # no folder
    d = tmp_path / "alerts"
    d.mkdir()
    (d / "notes.txt").write_text("x")
    (d / "2026_abc.alert").write_text("x")
    (d / f"2026_{DEAD_PID}.alert").write_text("x")
    assert screen.is_open() is False
    assert not (d / f"2026_{DEAD_PID}.alert").exists() and (d / "2026_abc.alert").exists()
    (d / "2026_1234.alert").write_text("x")
    assert screen.is_open() is True


@pytest.mark.parametrize("name", ["2026_\u00b2.alert", "2026_\u0663.alert", "2026_.alert", "x.alert"])
def test_is_open_survives_odd_marker_names(tmp_path, name):
    screen, _ = alert_screen(tmp_path)
    (tmp_path / "alerts").mkdir()
    (tmp_path / "alerts" / name).write_text("x", encoding="utf-8")
    assert screen.is_open() is False and (tmp_path / "alerts" / name).exists()


@pytest.mark.parametrize("image,started", [("chrome.exe", 0.0), ("python3", 9e12)])
def test_is_open_ignores_reused_pid(tmp_path, image, started):        # F7: other program or a later python
    screen, _ = alert_screen(tmp_path, image=image, started=started)
    (tmp_path / "alerts").mkdir()
    (tmp_path / "alerts" / "2026_1234.alert").write_text("x")
    assert screen.is_open() is False and not (tmp_path / "alerts" / "2026_1234.alert").exists()


def test_alert_marker(tmp_path):
    marker = AlertMarker(str(tmp_path / "alerts"), 4242, 1700000000000)
    marker.create()
    assert (tmp_path / "alerts" / "1700000000000_4242.alert").exists()
    marker.remove()
    marker.remove()
    assert not (tmp_path / "alerts" / "1700000000000_4242.alert").exists()
    remove_quietly(str(tmp_path / "missing"))


# ================================================================== CallMeBot
class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def test_whatsapp_missing_data():
    m = CallMeBotMessenger(urlopen=lambda *a, **k: pytest.fail("no request expected"))
    assert m.send("x", "", "k") == (False, "phone number or API key missing")
    assert m.send("x", "+49", " ")[0] is False


def test_whatsapp_ok_builds_url():
    urls = []
    m = CallMeBotMessenger(urlopen=lambda url, timeout: (urls.append(url), Resp(b"<p>Message  queued.</p>"))[1])
    assert m.send("Teams - @mention at 12:00", " +493023125001 ", "123456") == (True, "Message queued.")
    assert urls[0].startswith("https://api.callmebot.com/whatsapp.php?phone=%2B493023125001")
    assert "apikey=123456" in urls[0] and "%40mention" in urls[0]


def test_whatsapp_rejected_and_network_error_hide_key():
    m = CallMeBotMessenger(urlopen=lambda url, timeout: Resp(b"APIKey 999 is invalid"))
    assert m.send("x", "+49", "999") == (False, "APIKey *** is invalid")

    def boom(url, timeout):
        raise OSError(f"failed {url}")
    ok, info = CallMeBotMessenger(urlopen=boom).send("x", "+49", "secretkey")
    assert not ok and "request failed" in info and "secretkey" not in info


# ================================================================== settings store
def test_settings_store(tmp_path):
    store = JsonSettingsStore(str(tmp_path / "config.json"))
    assert store.load() == DEFAULTS                                     # missing
    store.save(dict(DEFAULTS, headline="NACHRICHT für dich"))
    assert "für" in (tmp_path / "config.json").read_text(encoding="utf-8")
    assert store.load()["headline"] == "NACHRICHT für dich" and not (tmp_path / "config.json.tmp").exists()
    (tmp_path / "config.json").write_text('{"headline": "half', encoding="utf-8")
    assert store.load()["headline"] == "NACHRICHT für dich"           # half-written: last good
    (tmp_path / "config.json").write_text("[" * 100000 + "]" * 100000, encoding="utf-8")
    assert store.load()["headline"] == "NACHRICHT für dich"           # absurd nesting 


def test_settings_store_bom_and_broken_first(tmp_path):
    (tmp_path / "config.json").write_bytes(b"\xef\xbb\xbf" + json.dumps({"color": "#112233"}).encode())
    assert JsonSettingsStore(str(tmp_path / "config.json")).load()["color"] == "#112233"
    (tmp_path / "c2.json").write_text("{broken", encoding="utf-8")
    assert JsonSettingsStore(str(tmp_path / "c2.json")).load() == DEFAULTS
    (tmp_path / "c3.json").write_text("null", encoding="utf-8")
    assert JsonSettingsStore(str(tmp_path / "c3.json")).load() == DEFAULTS


# ================================================================== event log
def test_event_log_record_recent_rotate(tmp_path):
    path = tmp_path / "events.log"
    log = FileEventLog(str(path), max_bytes=300)
    assert log.recent(7) == []
    log.record(toast(1, "Anna - hi"), "direct", True, enabled=False)
    assert not path.exists()
    for i in range(3):
        log.record(toast(i, f"m{i}", DIRECT), "direct", True, enabled=True)
    assert (tmp_path / "events.log.old").exists()                     # rotated on the way
    assert log.recent(7)[-1].endswith("text='m2'")
    assert all(line[:4].isdigit() for line in log.recent(7))


def test_event_log_reads_only_tail(tmp_path):
    path = tmp_path / "events.log"
    head = "2026-12-16 09:00:00 id=1 kind=direct alert=True text='first'\n"
    tail = "2026-12-16 12:00:00 id=2 kind=direct alert=True text='last'\n"
    path.write_text(head + ("  " + "x" * 200 + "\n") * 2000 + tail, encoding="utf-8")
    assert FileEventLog(str(path)).recent(7) == [tail.strip()]


def test_event_log_location_creates_file(tmp_path):
    log = FileEventLog(str(tmp_path / "e.log"))
    assert log.location() == str(tmp_path / "e.log") and (tmp_path / "e.log").exists()
    assert log.location() == str(tmp_path / "e.log")


def test_event_log_rotate_error_ignored(tmp_path):
    FileEventLog(str(tmp_path / "missing" / "e.log"))._rotate()


# ================================================================== system
def test_clock():
    c = SystemClock()
    assert c.time() > 0 and c.now().year >= 2026
    c.sleep(0)


def test_console_log_variants():
    out = io.StringIO()
    console_log("hello", 1, stream_of=lambda: out)
    assert "hello 1" in out.getvalue()
    console_log("x", stream_of=lambda: None)                         # pythonw: no stdout
    raw = io.BytesIO()
    cp = io.TextIOWrapper(raw, encoding="cp1252")
    console_log("Anna \U0001F600", stream_of=lambda: cp)
    cp.flush()
    assert b"Anna ?" in raw.getvalue()

    class Broken:
        encoding = "utf-8"

        def write(self, s):
            raise OSError("closed")

        def flush(self):
            pass
    console_log("x", stream_of=lambda: Broken())


def test_console_log_default_stream(capsys):
    console_log("to stdout")
    assert "to stdout" in capsys.readouterr().out



def test_opener():
    opened, ran = [], []
    Opener(opened.append).open("C:/x.log")
    command_opener("xdg-open", ran.append)("/tmp/x.log")
    assert opened == ["C:/x.log"] and ran == [["xdg-open", "/tmp/x.log"]]


# ================================================================== watcher process + shortcuts (OS-neutral)
def watcher(tmp_path, image="pythonw.exe", own=1000, started=0.0):
    """started: process start time (0 = long before the pid file was written)."""
    calls = {"launch": [], "kill": []}
    w = WatcherProcess(str(tmp_path / "w.pid"), ["C:/py/pythonw.exe", "C:/t/teams_watch.py"], "C:/t",
                       launch=lambda args, **kw: calls["launch"].append((args, kw)),
                       kill=calls["kill"].append,
                       image_of=lambda pid: image if pid != DEAD_PID else None,
                       started_at=lambda pid: started, own_pid=lambda: own, launch_options={"flag": 1},
                       sleep=lambda seconds: calls.setdefault("slept", []).append(seconds))
    return w, calls


@pytest.mark.parametrize("image,ok", [("python.exe", True), ("pythonw.exe", True), ("python3", True),
                                      ("python3.12", True), ("Python", True), ("chrome", False), (None, False),
                                      ("", False)])
def test_is_python(image, ok):
    assert is_python(image) is ok


def test_running_pid_states(tmp_path):
    w, _ = watcher(tmp_path)
    assert w.running_pid() is None
    (tmp_path / "w.pid").write_text("junk")
    assert w.running_pid() is None
    (tmp_path / "w.pid").write_text(str(DEAD_PID))
    assert w.running_pid() is None
    (tmp_path / "w.pid").write_text("4242")
    assert w.running_pid() == 4242
    other, _ = watcher(tmp_path, image="chrome.exe")
    assert other.running_pid() is None


def test_start_and_stop(tmp_path):
    w, calls = watcher(tmp_path)
    w.start()
    assert calls["launch"] == [(["C:/py/pythonw.exe", "C:/t/teams_watch.py"], {"cwd": "C:/t", "flag": 1})]
    (tmp_path / "w.pid").write_text("4242")
    state = {"alive": True}
    w.image_of = lambda pid: "pythonw.exe" if state["alive"] else None
    w.kill = lambda pid: (calls["kill"].append(pid), state.update(alive=False))
    assert w.stop(4242) is True
    assert calls["kill"] == [4242] and not (tmp_path / "w.pid").exists()


def test_stop_never_kills_other_program_and_cleans_up(tmp_path):
    w, calls = watcher(tmp_path, image="chrome.exe")
    (tmp_path / "w.pid").write_text("4242")
    assert w.stop(4242) is True and calls["kill"] == [] and not (tmp_path / "w.pid").exists()
    gone, calls = watcher(tmp_path, image=None)
    (tmp_path / "w.pid").write_text("4242")
    assert gone.stop(4242) is True and calls["kill"] == [] and not (tmp_path / "w.pid").exists()


def test_pid_reused_by_a_later_python_is_not_the_watcher(tmp_path):
    import time
    later, calls = watcher(tmp_path, started=time.time() + 100)
    (tmp_path / "w.pid").write_text("4242")
    assert later.running_pid() is None and later.claim() is True       # a new watcher may start
    (tmp_path / "w.pid").write_text("4242")
    assert later.stop(4242) is True and calls["kill"] == []            # and pytest is never killed


def test_unknown_start_time_is_not_trusted(tmp_path):
    w, _ = watcher(tmp_path, started=None)
    (tmp_path / "w.pid").write_text("4242")
    assert w.running_pid() is None
    os.remove(tmp_path / "w.pid")
    assert w._is_watcher(4242) is False                                # no pid file at all


def test_failed_kill_keeps_pid_file(tmp_path):
    w, calls = watcher(tmp_path)                                       # process survives the kill
    (tmp_path / "w.pid").write_text("4242")
    assert w.stop(4242) is False and (tmp_path / "w.pid").exists() and calls["kill"] == [4242]


def test_claim_and_release(tmp_path):
    w, _ = watcher(tmp_path, own=1000)
    assert w.claim() is True and (tmp_path / "w.pid").read_text() == "1000"
    assert w.claim() is True                                           # own pid: fine
    second, _ = watcher(tmp_path, own=2000)
    assert second.claim() is False                                     # another watcher runs
    second.release()                                                   # not its file: kept
    assert (tmp_path / "w.pid").read_text() == "1000"
    w.release()
    assert not (tmp_path / "w.pid").exists()
    w.release()                                                        # already gone: no error


def test_shortcut_file(tmp_path):
    path, created = tmp_path / "sub" / "Teams watcher.lnk", []
    s = ShortcutFile(str(path), lambda p: (created.append(p), open(p, "w").close()))
    assert s.is_enabled() is False
    s.enable()                                                         # creates the folder too
    assert s.is_enabled() and created == [str(path)]
    s.disable()
    assert not s.is_enabled()
    s.disable()


def test_stop_waits_for_an_asynchronous_sigterm(tmp_path):
    w, calls = watcher(tmp_path)
    (tmp_path / "w.pid").write_text("4242")
    checks = {"n": 0}

    def image(pid):                       # still alive for the first 3 checks after the kill
        checks["n"] += 1
        return "python3" if checks["n"] <= 4 else None
    w.image_of = image
    assert w.stop(4242) is True and len(calls["slept"]) == 3 and not (tmp_path / "w.pid").exists()


def test_stop_gives_up_after_the_wait(tmp_path):
    w, calls = watcher(tmp_path)
    (tmp_path / "w.pid").write_text("4242")
    assert w.stop(4242) is False and sum(calls["slept"]) >= 5.0


def test_dead_pid_never_collides_with_example_pids():
    from conftest import EXAMPLE_PIDS
    assert DEAD_PID not in EXAMPLE_PIDS
