"""Clock, console logger and opener (files / URLs)."""
import datetime
import sys
import time


class SystemClock:
    def time(self):
        return time.time()

    def sleep(self, seconds):
        time.sleep(seconds)

    def now(self):
        return datetime.datetime.now()


def console_log(*parts, stream_of=lambda: sys.stdout):
    """print with a time stamp; never raises (pythonw has no console, cp1252 consoles reject emoji)."""
    stream = stream_of()
    if not stream:
        return
    line = " ".join([time.strftime("%H:%M:%S")] + [str(p) for p in parts])
    try:
        print(line, file=stream, flush=True)
    except UnicodeEncodeError:
        encoding = getattr(stream, "encoding", None) or "ascii"
        print(line.encode(encoding, "replace").decode(encoding), file=stream, flush=True)
    except OSError:
        pass


class Opener:
    """ports.Opener: open a file or URL with its default program. `open_fn` is OS-specific
    (Windows shell, macOS `open`, Linux `xdg-open`) and comes from platforms.py."""

    def __init__(self, open_fn):
        self.open_fn = open_fn

    def open(self, target):
        self.open_fn(target)


def command_opener(command, run):
    """open_fn that runs `command target` without waiting (macOS / Linux)."""
    def open_fn(target):
        run([command, target])
    return open_fn
