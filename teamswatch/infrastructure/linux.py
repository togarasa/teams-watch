"""Everything Linux-specific (see docs/research.md): Teams notifications from the session D-Bus via
dbus-monitor, the active window via xdotool (X11), monitors via xrandr, .desktop files, xdg-open."""
import os
import re
import subprocess
import threading
import time

from ..domain.model import Snapshot, Toast

NOTIFY_RULE = "type='method_call',interface='org.freedesktop.Notifications',member='Notify'"
MONITOR_COMMAND = ["dbus-monitor", "--session", NOTIFY_RULE]
KEEP_SECONDS = 600          # notifications are kept this long (D-Bus has no "still shown" state)
TEAMS_WINDOW_WORDS = ("microsoft teams", "teams-for-linux")
_STRING_START = re.compile(r'^\s{3}string "(.*)$')
HEADERS = ("method call", "signal", "method return", "error")
DUPLICATE_SECONDS = 5       # the same text again within this time = an update of the same notification
RESTART_SECONDS = 30        # a stopped dbus-monitor is restarted at most this often


class NotifyStream:
    """Streaming parser for dbus-monitor output. feed(line) returns (app_name, summary, body) as soon as the
    4th top-level string of a Notify call is complete - never waiting for the next message .
    Notify(app_name, replaces_id, app_icon, summary, body, ...). dbus-monitor prints strings unescaped, so a
    string ends at the first line ending with '"'; a header line inside a string is text, not a header."""

    def __init__(self):
        self.in_call, self.strings, self.current = False, [], None

    def feed(self, line):
        line = line.rstrip("\r\n")
        if self.current is not None:                          # inside a multi-line string
            self.current.append(line)
            if line.endswith('"'):
                return self._string("\n".join(self.current)[:-1])
            return None
        if line.startswith(HEADERS):
            self.in_call, self.strings = "member=Notify" in line, []
            return None
        match = _STRING_START.match(line)                     # top level = exactly 3 spaces
        if not (self.in_call and match and len(self.strings) < 4):
            return None
        rest = match.group(1)
        if rest.endswith('"'):
            return self._string(rest[:-1])
        self.current = [rest]
        return None

    def _string(self, value):
        self.current = None
        self.strings.append(value)
        if len(self.strings) == 4:
            self.in_call = False
            return self.strings[0], self.strings[2], self.strings[3]
        return None


def parse_notify_calls(lines):
    """All Notify calls in dbus-monitor output: [(app_name, summary, body)]."""
    stream = NotifyStream()
    return [call for call in (stream.feed(line) for line in lines) if call]


def is_teams(app_name, summary, body, app_words):
    """Words with a dot are web origins (the Teams web app; browsers put the site into the text),
    words without are app names, matched against app_name only - so a Thunderbird reminder that merely
    mentions 'Microsoft Teams' is not Teams ."""
    app, text = app_name.lower(), f"{summary} {body}".lower()
    return any((word in text) if "." in word else (word in app) for word in app_words)


class DbusNotificationSource:
    """ports.NotificationSource. A background thread reads dbus-monitor; read() returns the Teams
    notifications of the last KEEP_SECONDS. There is no chat id on D-Bus, so link is None (unknown).
    A stopped dbus-monitor is restarted ; its error text is reported once."""

    def __init__(self, app_words, popen=subprocess.Popen, clock=time.time):
        self.app_words = [w.lower() for w in app_words]
        self.popen, self.clock = popen, clock
        self.items, self.next_id, self.error = [], 1, None
        self.lock, self.thread, self.process, self.last_start = threading.Lock(), None, None, None

    def _pump(self, process):
        stream = NotifyStream()
        for line in process.stdout:
            call = stream.feed(line)
            if call:
                self._add(*call)
        details, stderr = "", getattr(process, "stderr", None)
        if stderr is not None:
            details = stderr.read().strip()[:300]
        self.error = "dbus-monitor stopped" + (f": {details}" if details else "")

    def _add(self, app_name, summary, body):
        if not is_teams(app_name, summary, body, self.app_words):
            return
        text = " - ".join(p for p in (summary.strip(), body.strip()) if p)
        now = self.clock()
        with self.lock:
            if any(toast.text == text and now - t < DUPLICATE_SECONDS for t, toast in self.items):
                return                                           # an update (replaces_id) of the same one
            raw = f"app={app_name!r} summary={summary!r} body={body!r}"
            self.items.append((now, Toast(self.next_id, text, raw, None)))
            self.next_id += 1

    def start(self):
        self.last_start, self.error = self.clock(), None
        try:
            self.process = self.popen(MONITOR_COMMAND, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                      text=True, errors="replace")
        except OSError as error:   # dbus-monitor not installed
            self.error = f"dbus-monitor not available: {error}"
            return
        self.thread = threading.Thread(target=self._pump, args=(self.process,), daemon=True)
        self.thread.start()

    def close(self):
        if self.process is not None:
            try:
                self.process.terminate()
            except (OSError, AttributeError):
                pass

    def read(self):
        if self.last_start is None or (self.error and self.clock() - self.last_start >= RESTART_SECONDS):
            error = self.error
            self.start()
            if error:
                raise RuntimeError(f"{error} - restarted")
        if self.error:
            raise RuntimeError(self.error)
        with self.lock:
            cutoff = self.clock() - KEEP_SECONDS
            self.items = [(t, toast) for t, toast in self.items if t >= cutoff]
            return Snapshot(None, tuple(toast for _, toast in self.items))


def run_text(args, run=subprocess.run):
    try:
        out = run(args, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout if out.returncode == 0 else ""


class X11Foreground:
    """ports.Foreground: title of the active window (xdotool, X11). Wayland / no xdotool -> False."""

    def __init__(self, run=run_text):
        self.run = run

    def teams_in_front(self):
        title = self.run(["xdotool", "getactivewindow", "getwindowname"]).lower()
        return any(word in title for word in TEAMS_WINDOW_WORDS)


def displays(run=run_text):
    """[(x, y, width, height)] of every monitor from `xrandr --listmonitors`; [] if unknown."""
    screens = []
    for match in re.finditer(r"(\d+)/\d+x(\d+)/\d+\+(-?\d+)\+(-?\d+)", run(["xrandr", "--listmonitors"])):
        w, h, x, y = (int(v) for v in match.groups())
        screens.append((x, y, w, h))
    return screens


def autostart_folder(env):
    return os.path.join(env.get("XDG_CONFIG_HOME") or os.path.join(env.get("HOME", ""), ".config"), "autostart")


def desktop_folder(env, run=run_text):
    return run(["xdg-user-dir", "DESKTOP"]).strip() or os.path.join(env.get("HOME", ""), "Desktop")


def exec_quote(argument):
    """One argument of a .desktop Exec line, per the freedesktop spec: inside double quotes the characters
    double quote, backtick, dollar and backslash get a backslash; '%' becomes '%%'; then the value-level
    escape doubles every backslash."""
    quoted = "".join("\\" + ch if ch in '"`$\\' else ch for ch in argument).replace("%", "%%")
    return '"' + quoted.replace("\\", "\\\\") + '"'


def desktop_entry_writer(name, command, cwd, icon):
    """create(path) for ShortcutFile: a freedesktop .desktop file (autostart or launcher)."""
    def create(path):
        exec_line = " ".join(exec_quote(part) for part in command)
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"[Desktop Entry]\nType=Application\nName={name}\nExec={exec_line}\nPath={cwd}\n"
                    f"Icon={icon}\nTerminal=false\nX-GNOME-Autostart-enabled=true\n")
        os.chmod(path, 0o755)   # GNOME only starts trusted, executable launchers
    return create


def xdg_open_command():
    return "xdg-open"
