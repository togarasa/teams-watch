"""ports.EventLog: local text log of every Teams notification, to tune the filter. Rotates at 1 MB."""
import os
import time

MAX_BYTES = 1_000_000
TAIL_BYTES = 64 * 1024


class FileEventLog:
    def __init__(self, path, max_bytes=MAX_BYTES, clock=time):
        self.path, self.max_bytes, self.clock = path, max_bytes, clock

    def location(self):
        if not os.path.exists(self.path):
            open(self.path, "a", encoding="utf-8").close()
        return self.path

    def _rotate(self):
        try:
            if os.path.getsize(self.path) > self.max_bytes:
                os.replace(self.path, self.path + ".old")   # one old file is kept
        except OSError:
            pass

    def record(self, toast, kind, wanted, enabled):
        if not enabled:
            return
        self._rotate()
        stamp = self.clock.strftime("%Y-%m-%d %H:%M:%S")
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(f"{stamp} id={toast.id} kind={kind} alert={wanted} text={toast.text!r}\n  {toast.payload}\n")

    def recent(self, count):
        """Header lines of the last `count` entries; reads only the end of the file."""
        try:
            with open(self.path, "rb") as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - TAIL_BYTES))
                tail = f.read().decode("utf-8", "replace").splitlines()
        except OSError:
            return []
        return [line.rstrip() for line in tail if line[:4].isdigit()][-count:]
