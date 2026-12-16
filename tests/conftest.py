"""Shared test helpers: fake ports, sample toasts, a fake notification DB. Nothing real is touched."""
import datetime
import os
import sqlite3
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from teamswatch.domain.classification import launch_of  # noqa: E402
from teamswatch.domain.model import Snapshot, Toast  # noqa: E402
from teamswatch.domain.settings import DEFAULTS  # noqa: E402

EXAMPLE_PIDS = {77, 1000, 1234, 2000, 4242, 999999}   # fixed pids the tests use for "some other process"


def _dead_pid():
    """A pid whose process has ended - never one of EXAMPLE_PIDS (CI runners hand out small pids, and a
    collision once made a 'live' example pid look dead)."""
    while True:
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        if p.pid not in EXAMPLE_PIDS:
            return p.pid


DEAD_PID = _dead_pid()

# sample toast payloads (launch links as documented in docs/research.md)
DIRECT = ('<toast launch="msteams:/l/message/19:aaa_bbb@unq.gbl.spaces/1"><visual><binding>'
          '<text>Anna</text><text>hi &amp; hello</text></binding></visual></toast>')
GROUP = '<toast launch="msteams:/l/message/19:abc@thread.v2/1"><text>QA Team</text><text>Bob: deploy done</text></toast>'
MENTION = '<toast launch="msteams:/l/message/19:abc@thread.v2/1"><text>Bob mentioned you in QA Team</text></toast>'
MEETING = '<toast launch="msteams:/l/meetup-join/19:meeting_xyz@thread.v2/0"><text>Daily starts in 5 min</text></toast>'
OTHER = '<toast launch="msteams:/l/activity"><text>Carl liked your message</text></toast>'


def cfg(**overrides):
    return dict(DEFAULTS, **overrides)


def toast(nid, text, payload=DIRECT, link="auto"):
    """A Windows-style toast: link from the payload's launch attribute (pass link=None for 'unknown')."""
    return Toast(nid, text, payload, launch_of(payload) if link == "auto" else link)


def snap(badge, *toasts):
    return Snapshot(badge, tuple(toasts))


# ------------------------------------------------------------------ fake ports
class FakeClock:
    def __init__(self, start=0.0, local=datetime.datetime(2026, 12, 16, 12, 0)):
        self.t, self.local, self.sleeps = start, local, []

    def time(self):
        return self.t

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.t += seconds

    def now(self):
        return self.local + datetime.timedelta(seconds=self.t)


class FakeSource:
    """timeline(t) -> Snapshot, or an Exception instance to raise."""

    def __init__(self, timeline, clock):
        self.timeline, self.clock = timeline, clock

    def read(self):
        result = self.timeline(self.clock.t)
        if isinstance(result, Exception):
            raise result
        return result

    def close(self):
        self.closed = True


class FakeAlert:
    def __init__(self, open_at=lambda t: False, clock=None):
        self.shown, self.open_at, self.clock = [], open_at, clock

    def show(self, message, cfg):
        self.shown.append((self.clock.t if self.clock else None, message, cfg))

    def is_open(self):
        return self.open_at(self.clock.t if self.clock else 0)


class FakeMessenger:
    def __init__(self, result=(True, "Message queued")):
        self.sent, self.result = [], result

    def send(self, text, phone, apikey):            # mirrors CallMeBotMessenger's own check
        if not (phone or "").strip() or not (apikey or "").strip():
            return False, "phone number or API key missing"
        self.sent.append((text, phone, apikey))
        return self.result


class FakeSettings:
    def __init__(self, values=None):
        self.values, self.saved = cfg(**(values or {})), []

    def load(self):
        return dict(self.values)

    def save(self, values):
        self.saved.append(values)
        self.values = dict(values)


class FakeForeground:
    def __init__(self, front=lambda: False):
        self.front = front

    def teams_in_front(self):
        return self.front()


class FakeEvents:
    def __init__(self, lines=()):
        self.records, self.lines, self.path = [], list(lines), "events.log"

    def record(self, toast, kind, wanted, enabled):
        self.records.append((toast.id, kind, wanted, enabled))

    def recent(self, count):
        return self.lines[-count:]

    def location(self):
        return self.path


class FakeWatcher:
    def __init__(self, pid=None, stops=True):
        self.pid, self.started, self.stopped, self.stops = pid, 0, [], stops

    def running_pid(self):
        return self.pid

    def start(self):
        self.started += 1

    def stop(self, pid):
        self.stopped.append(pid)
        if self.stops:
            self.pid = None
        return self.stops


class FakeAutostart:
    def __init__(self, on=False):
        self.on = on

    def is_enabled(self):
        return self.on

    def enable(self):
        self.on = True

    def disable(self):
        self.on = False


class FakeOpener:
    def __init__(self):
        self.opened = []

    def open(self, target):
        self.opened.append(target)


def make_wpn_db(path, toasts=(), badge=None, other_app=(), raw_rows=()):
    """Fake wpndatabase.db. toasts/other_app: [(id, payload str)]; raw_rows: [(id, handler, type, bytes)]."""
    con = sqlite3.connect(path)
    con.execute("create table NotificationHandler (RecordId integer, PrimaryId text)")
    con.execute("create table Notification (Id integer, HandlerId integer, Type text, Payload blob)")
    con.execute("insert into NotificationHandler values (1, 'MSTeams_8wekyb3d8bbwe!MSTeams')")
    con.execute("insert into NotificationHandler values (2, 'Microsoft.Office.OUTLOOK.EXE.15')")
    for nid, payload in toasts:
        con.execute("insert into Notification values (?, 1, 'toast', ?)", (nid, payload.encode()))
    for nid, payload in other_app:
        con.execute("insert into Notification values (?, 2, 'toast', ?)", (nid, payload.encode()))
    for row in raw_rows:
        con.execute("insert into Notification values (?, ?, ?, ?)", row)
    if badge is not None:
        con.execute("insert into Notification values (9999, 1, 'badge', ?)", (f'<badge value="{badge}"/>'.encode(),))
    con.commit()
    con.close()


@pytest.fixture
def clock():
    return FakeClock()


def make_tk(factory=None):
    """tk.Tk() (or factory()), retried once: GitHub's Windows runners sometimes fail to read Tk's own
    library files ("Can't find a usable tk.tcl") on the first try."""
    import tkinter as tk
    factory = factory or tk.Tk
    try:
        return factory()
    except tk.TclError:
        return factory()
