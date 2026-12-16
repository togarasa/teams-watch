"""Reading a live notification database safely, and the Windows source (wpndatabase.db, docs/research.md).
The OS keeps these SQLite files locked, so they are copied (with their WAL files), read, and the copy is
deleted at once: it holds the notifications of ALL apps, not only Teams."""
import os
import re
import shutil
import sqlite3

from ..domain.classification import launch_of, visible_text
from ..domain.model import Snapshot, Toast

TEAMS_APP = "MSTeams%"
_QUERY = ("select n.Id, n.Type, n.Payload from Notification n "
          "join NotificationHandler h on h.RecordId = n.HandlerId "
          "where h.PrimaryId like ? and n.Type in ('toast', 'badge') order by n.Id")
BADGE_RE = re.compile(r'value="(\d+)"')
SUFFIXES = ("", "-wal", "-shm")


def decode(value):
    """DB payload (bytes, str or None) -> str; broken UTF-8 never stops the watcher."""
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).decode("utf-8", "replace")
    return str(value)


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


class CopiedSqlite:
    def __init__(self, source_path, work_dir, name="copy.db"):
        self.source_path, self.work_dir, self.name = source_path, work_dir, name

    def _copy(self):
        os.makedirs(self.work_dir, exist_ok=True)
        target = os.path.join(self.work_dir, self.name)
        for suffix in SUFFIXES:
            try:
                shutil.copyfile(self.source_path + suffix, target + suffix)
            except FileNotFoundError:
                if suffix == "":
                    raise
                _remove(target + suffix)   # never pair a fresh DB with an old WAL
        return target

    def query(self, sql, params=()):
        copy = self._copy()
        try:
            con = sqlite3.connect(copy)
            try:
                return con.execute(sql, params).fetchall()
            finally:
                con.close()
        finally:
            for suffix in SUFFIXES + ("-journal",):
                _remove(copy + suffix)


class WpnDatabase:
    """ports.NotificationSource for Windows: Teams toasts (with their launch link) and the unread badge."""

    def __init__(self, source_path, work_dir):
        self.db = CopiedSqlite(source_path, work_dir, "wpn.db")

    def close(self):
        """Nothing to stop: every read is a one-off copy."""

    def read(self):
        badge, toasts = None, []
        for nid, kind, payload in self.db.query(_QUERY, (TEAMS_APP,)):
            text = decode(payload)
            if kind == "badge":
                match = BADGE_RE.search(text)
                if match:
                    badge = max(badge or 0, int(match.group(1)))
            else:
                toasts.append(Toast(nid, visible_text(text), text, launch_of(text)))
        return Snapshot(badge, tuple(toasts))
