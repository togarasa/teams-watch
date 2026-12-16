"""Everything macOS-specific (see docs/research.md): Teams notifications from the Notification Center
database, the frontmost app via lsappinfo, monitors via CoreGraphics, LaunchAgent and .command files."""
import ctypes
import os
import plistlib
import subprocess

from ..domain.model import Snapshot, Toast
from .notification_db import CopiedSqlite

TEAMS_BUNDLES = "com.microsoft.teams%"       # new Teams: com.microsoft.teams2, classic: com.microsoft.teams
_QUERY = ("select r.rowid, r.data from record r join app a on a.app_id = r.app_id "
          "where a.identifier like ? order by r.rowid")
LAUNCH_AGENT_LABEL = "com.teamswatch.watcher"
CHAT_ID_HINTS = ("19:", "@thread", "unq.gbl.spaces")
CG_PATH = "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"


def database_candidates(home, darwin_user_dir):
    """macOS 15+ first (Group Container, needs Full Disk Access), then the older per-user location."""
    paths = [os.path.join(home, "Library", "Group Containers", "group.com.apple.usernoted", "db2", "db")]
    if darwin_user_dir:
        paths.append(os.path.join(darwin_user_dir, "com.apple.notificationcenter", "db2", "db"))
    return paths


def darwin_user_dir(run=subprocess.run):
    try:
        return run(["getconf", "DARWIN_USER_DIR"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def parse_record(blob):
    """(text, link) from a record's binary plist. Keys per forensic write-ups: req -> titl/subt/body/thre.
    The thread id counts as a chat link only if it looks like a Teams chat id; else link is None (unknown)."""
    try:
        data = plistlib.loads(bytes(blob))
    except Exception:   # not a plist / corrupt: keep the record, but without content
        return "", None
    req = data.get("req") if isinstance(data, dict) and isinstance(data.get("req"), dict) else data
    if not isinstance(req, dict):
        return "", None
    parts = [str(req.get(key, "")).strip() for key in ("titl", "subt", "body")]
    thread = str(req.get("thre", "") or "")
    link = thread if any(hint in thread for hint in CHAT_ID_HINTS) else None
    return " - ".join(p for p in parts if p), link


class MacNotificationDb:
    """ports.NotificationSource for macOS. badge is not stored in this DB, so it is None."""

    def __init__(self, candidates, work_dir):
        self.candidates, self.work_dir = candidates, work_dir

    def close(self):
        """Nothing to stop: every read is a one-off copy."""

    def _database(self):
        for path in self.candidates:
            if os.path.isfile(path) and os.path.getsize(path) > 0:
                return path
        raise FileNotFoundError("macOS notification database not readable - give the Python that runs the "
                                "watcher Full Disk Access (System Settings > Privacy & Security)")

    def read(self):
        rows = CopiedSqlite(self._database(), self.work_dir).query(_QUERY, (TEAMS_BUNDLES,))
        toasts = []
        for rowid, blob in rows:
            text, link = parse_record(blob or b"")
            toasts.append(Toast(rowid, text, f"plist {len(blob or b'')} bytes, thread={link!r}", link))
        return Snapshot(None, tuple(toasts))


def run_text(args, run=subprocess.run):
    try:
        out = run(args, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout if out.returncode == 0 else ""


class MacForeground:
    """ports.Foreground: bundle id of the frontmost app via lsappinfo (no extra permission needed)."""

    def __init__(self, run=run_text):
        self.run = run

    def teams_in_front(self):
        front = self.run(["lsappinfo", "front"]).strip()
        if not front:
            return False
        return "com.microsoft.teams" in self.run(["lsappinfo", "info", "-only", "bundleid", front])


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class _Size(ctypes.Structure):
    _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]


class _Rect(ctypes.Structure):
    _fields_ = [("origin", _Point), ("size", _Size)]


def _core_graphics():
    cg = ctypes.cdll.LoadLibrary(CG_PATH)
    cg.CGDisplayBounds.restype = _Rect
    cg.CGDisplayBounds.argtypes = [ctypes.c_uint32]
    return cg


def displays(load=_core_graphics, max_displays=16):
    """[(x, y, width, height)] in points for every active display; [] if CoreGraphics is unavailable."""
    try:
        cg = load()
    except OSError:
        return []
    ids, count = (ctypes.c_uint32 * max_displays)(), ctypes.c_uint32(0)
    if cg.CGGetActiveDisplayList(max_displays, ids, ctypes.pointer(count)) != 0:
        return []
    screens = []
    for display in ids[: count.value]:
        rect = cg.CGDisplayBounds(display)
        screens.append((int(rect.origin.x), int(rect.origin.y), int(rect.size.width), int(rect.size.height)))
    return screens


def launch_agents_folder(home):
    return os.path.join(home, "Library", "LaunchAgents")


def launch_agent_writer(command, cwd):
    """create(path) for ShortcutFile: a LaunchAgent that starts the watcher at login."""
    def create(path):
        with open(path, "wb") as f:
            plistlib.dump({"Label": LAUNCH_AGENT_LABEL, "ProgramArguments": list(command),
                           "WorkingDirectory": cwd, "RunAtLoad": True}, f)
    return create


def shell_quote(text):
    return "'" + text.replace("'", "'\\''") + "'"


def command_file_writer(command, cwd):
    """create(path) for ShortcutFile: a double-clickable .command script (desktop launcher)."""
    def create(path):
        quoted = " ".join(shell_quote(part) for part in command)
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"#!/bin/sh\ncd {shell_quote(cwd)} && exec {quoted}\n")
        os.chmod(path, 0o755)
    return create


def open_command():
    return "open"
