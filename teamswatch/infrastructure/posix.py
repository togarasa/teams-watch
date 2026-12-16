"""Shared by macOS and Linux: process info through `ps`, stopping a process, launching detached."""
import datetime
import os
import signal
import subprocess

# ps prints the start time in the C locale as e.g. "Wed Dec 16 14:00:01 2026"
LSTART_FORMAT = "%a %b %d %H:%M:%S %Y"
DETACHED_LAUNCH = {"start_new_session": True, "stdin": subprocess.DEVNULL,
                   "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}


def ps_run(args):
    """Run ps in the C locale; returns its stdout ('' on any error)."""
    try:
        out = subprocess.run(["ps"] + args, capture_output=True, text=True, timeout=5,
                             env=dict(os.environ, LC_ALL="C", LANG="C"))
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout if out.returncode == 0 else ""


def _valid_pid(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    return pid if 0 < pid < 2 ** 31 else None


def process_image(pid, run=ps_run):
    """Lower-case program name of a running process (basename), or None."""
    pid = _valid_pid(pid)
    if pid is None:
        return None
    line = run(["-p", str(pid), "-o", "comm="]).strip()
    return os.path.basename(line).lower() or None


def process_start_time(pid, run=ps_run):
    """Unix time when the process started (1 s resolution), or None."""
    pid = _valid_pid(pid)
    if pid is None:
        return None
    text = " ".join(run(["-p", str(pid), "-o", "lstart="]).split())
    try:
        local = datetime.datetime.strptime(text, LSTART_FORMAT)
    except ValueError:
        return None
    # ps prints local time; in the repeated hour at the end of DST it is ambiguous: take the later instant,
    # so a pid reused by a newer process never looks older than the pid file
    return max(local.replace(fold=0).timestamp(), local.replace(fold=1).timestamp())


def kill_process(pid, kill=os.kill):
    """SIGTERM; a process that is already gone is fine."""
    try:
        kill(int(pid), getattr(signal, "SIGTERM", 15))
    except (OSError, ValueError):
        pass


def run_detached(args):
    """Start a helper (opener) without waiting for it."""
    subprocess.Popen(args, **DETACHED_LAUNCH)
