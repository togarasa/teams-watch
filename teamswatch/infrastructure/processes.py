"""OS-neutral process adapters: ports.WatcherControl (the background watcher) and ports.Autostart.
The OS details (start command, kill, process info, shortcut format) are injected by platforms.py."""
import os
import time

CLOCK_SLACK_SECONDS = 2
STOP_WAIT_SECONDS, STOP_POLL_SECONDS = 5.0, 0.1


def is_python(image):
    """python.exe, pythonw.exe, python3, python3.12, Python (macOS framework) ..."""
    return bool(image) and image.lower().startswith("python")


def started_before(started_at, pid, path):
    """True if process `pid` started before `path` was written (so the file really belongs to it)."""
    try:
        written = os.path.getmtime(path)
    except OSError:
        return False
    started = started_at(pid)
    return started is not None and started <= written + CLOCK_SLACK_SECONDS


class WatcherProcess:
    """The watcher writes its pid to `pidfile`. A pid is trusted only if it is a python process that
    started before the pid file was written: a stale pid file whose pid was later reused by another
    program (even another python) can never make the Stop button kill it or block a new watcher."""

    def __init__(self, pidfile, start_command, cwd, launch, kill, image_of, started_at,
                 own_pid=os.getpid, launch_options=None, sleep=time.sleep):
        self.pidfile, self.start_command, self.cwd = pidfile, start_command, cwd
        self.launch, self.kill, self.image_of, self.started_at = launch, kill, image_of, started_at
        self.own_pid, self.launch_options, self.sleep = own_pid, dict(launch_options or {}), sleep

    def _is_watcher(self, pid):
        return is_python(self.image_of(pid)) and started_before(self.started_at, pid, self.pidfile)

    def running_pid(self):
        try:
            with open(self.pidfile) as f:
                pid = int(f.read().strip())
        except (OSError, ValueError):
            return None
        return pid if self._is_watcher(pid) else None

    def start(self):
        self.launch(list(self.start_command), cwd=self.cwd, **self.launch_options)

    def stop(self, pid):
        """Kill the watcher. The pid file is removed only when the watcher is really gone, so a failed
        kill never lets a second watcher start. Returns True when no watcher runs under `pid` any more."""
        if not self._is_watcher(pid):          # already gone, or pid reused: never kill, just clean up
            self.release(pid)
            return True
        self.kill(pid)
        waited = 0.0
        while self._is_watcher(pid):                # SIGTERM is asynchronous 
            if waited >= STOP_WAIT_SECONDS:
                return False
            self.sleep(STOP_POLL_SECONDS)
            waited += STOP_POLL_SECONDS
        self.release(pid)
        return True

    def claim(self):
        """Called by the watcher itself: False if another watcher already runs, else writes the pid file."""
        other = self.running_pid()
        if other and other != self.own_pid():
            return False
        with open(self.pidfile, "w") as f:
            f.write(str(self.own_pid()))
        return True

    def release(self, pid=None):
        """Remove the pid file if it still names `pid` (default: this process)."""
        pid = self.own_pid() if pid is None else pid
        try:
            with open(self.pidfile) as f:
                mine = f.read().strip() == str(pid)
            if mine:   # closed first: Windows cannot delete an open file
                os.remove(self.pidfile)
        except OSError:
            pass


class ShortcutFile:
    """ports.Autostart, and the desktop launcher: a file whose existence means 'on'.
    `create(path)` writes the OS-specific file (.lnk, .desktop, LaunchAgent .plist, .command)."""

    def __init__(self, path, create):
        self.path, self.create = path, create

    def is_enabled(self):
        return os.path.exists(self.path)

    def enable(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        self.create(self.path)

    def disable(self):
        if os.path.exists(self.path):
            os.remove(self.path)
