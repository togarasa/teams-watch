"""ports.AlertScreen: the full-screen alert runs as its own process (it must outlive the watcher).
Windows: blue_alert.ps1 (PowerShell). macOS / Linux: teams_alert.py (tkinter). The command is injected.

While open, an alert keeps marker_dir/<time>_<pid>.alert. A marker counts only if its pid is a running
alert process that started before the marker was written; stale markers are removed."""
import base64
import os

from .processes import started_before


def b64(text):
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def python_alert_command(python, script, message, cfg, marker_dir):
    """Command line of the tkinter alert (macOS / Linux)."""
    args = [python, script, "--marker-dir", marker_dir, "--message-b64", b64(message), "--head-b64", b64(cfg["headline"]),
            "--color", cfg["color"], "--darken-minutes", str(cfg["darken_minutes"])]
    if not cfg["beep"]:
        args.append("--no-beep")
    return args


class AlertLauncher:
    def __init__(self, command, marker_dir, launch, is_alert_image, image_of, started_at, launch_options=None):
        self.command, self.marker_dir, self.launch = command, marker_dir, launch
        self.is_alert_image, self.image_of, self.started_at = is_alert_image, image_of, started_at
        self.launch_options = dict(launch_options or {})

    def show(self, message, cfg):
        self.launch(self.command(message, cfg), **self.launch_options)

    def _alive(self, pid, marker):
        return self.is_alert_image(self.image_of(pid)) and started_before(self.started_at, pid, marker)

    def is_open(self):
        if not os.path.isdir(self.marker_dir):
            return False
        is_open = False
        for name in os.listdir(self.marker_dir):
            if not name.endswith(".alert"):
                continue
            pid = name[: -len(".alert")].rsplit("_", 1)[-1]
            if not (pid.isascii() and pid.isdigit()):    # '²' is isdigit() but not int()-able
                continue
            marker = os.path.join(self.marker_dir, name)
            if self._alive(int(pid), marker):
                is_open = True
            else:
                remove_quietly(marker)
        return is_open


class AlertMarker:
    """Written by the tkinter alert itself (blue_alert.ps1 writes its own)."""

    def __init__(self, marker_dir, pid, clock_ms):
        self.path = os.path.join(marker_dir, f"{clock_ms}_{pid}.alert")

    def create(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("Teams")

    def remove(self):
        remove_quietly(self.path)


def remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        pass
