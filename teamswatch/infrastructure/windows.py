"""Everything Windows-specific: process info, active window, notification DB path, PowerShell alert,
taskkill, .lnk shortcuts, shell open. Wired by platforms.py."""
import ctypes
import os
import subprocess
import sys
from ctypes import wintypes

from .alert_screen import b64

STILL_ACTIVE = 259
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TEAMS_IMAGES = ("ms-teams.exe", "teams.exe")


def process_image(pid):
    """Lower-case exe name of a running process, or None if it is not running or not accessible."""
    k32 = ctypes.windll.kernel32
    try:
        handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    except (TypeError, ValueError, OverflowError, ctypes.ArgumentError):   # junk or huge pid
        return None
    if not handle:
        return None
    try:
        code = wintypes.DWORD()
        k32.GetExitCodeProcess(handle, ctypes.byref(code))
        if code.value != STILL_ACTIVE:
            return None
        buf, size = ctypes.create_unicode_buffer(520), wintypes.DWORD(520)
        if not k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return None
        return os.path.basename(buf.value).lower()
    finally:
        k32.CloseHandle(handle)


FILETIME_EPOCH_OFFSET = 11644473600   # seconds between 1601-01-01 and 1970-01-01


def process_start_time(pid):
    """Unix time when the process started, or None."""
    k32 = ctypes.windll.kernel32
    try:
        handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    except (TypeError, ValueError, OverflowError, ctypes.ArgumentError):
        return None
    if not handle:
        return None
    try:
        created, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
        if not k32.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited),
                                   ctypes.byref(kernel), ctypes.byref(user)):
            return None
        ticks = (created.dwHighDateTime << 32) | created.dwLowDateTime   # 100 ns since 1601
        return ticks / 10_000_000 - FILETIME_EPOCH_OFFSET
    finally:
        k32.CloseHandle(handle)


def foreground_pid():
    pid = wintypes.DWORD()
    user32 = ctypes.windll.user32
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    return pid.value


class WindowsForeground:
    """ports.Foreground: is a Teams window the active window?"""

    def __init__(self, image_of=process_image, front_pid=foreground_pid):
        self.image_of, self.front_pid = image_of, front_pid

    def teams_in_front(self):
        return self.image_of(self.front_pid()) in TEAMS_IMAGES


# ------------------------------------------------------------------ paths and process launching
DETACHED_PROCESS, CREATE_NEW_PROCESS_GROUP, CREATE_NO_WINDOW = 0x00000008, 0x00000200, 0x08000000
WATCHER_LAUNCH = {"creationflags": DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW}
# Do NOT add DETACHED_PROCESS to the alert: with it PowerShell exits at once.
ALERT_LAUNCH = {"creationflags": CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW, "close_fds": True}
ALERT_IMAGES = ("powershell.exe", "pwsh.exe")


def notification_db(env):
    return os.path.join(env.get("LOCALAPPDATA", ""), r"Microsoft\Windows\Notifications\wpndatabase.db")


def startup_folder(env):
    return os.path.join(env.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")


CSIDL_DESKTOPDIRECTORY = 0x10


def shell_desktop():
    """The real Desktop folder (may be redirected, e.g. to OneDrive); '' if the shell cannot say."""
    buf = ctypes.create_unicode_buffer(520)
    try:
        ok = ctypes.windll.shell32.SHGetFolderPathW(None, CSIDL_DESKTOPDIRECTORY, None, 0, buf) == 0
    except (AttributeError, OSError):   # not on Windows
        return ""
    return buf.value if ok else ""


def desktop_folder(env, shell=shell_desktop):
    return shell() or os.path.join(env.get("USERPROFILE", ""), "Desktop")


def gui_python(executable=sys.executable, exists=os.path.exists):
    """pythonw.exe next to the running python (no console window), else plain 'pythonw'."""
    candidate = os.path.join(os.path.dirname(executable), "pythonw.exe")
    return candidate if exists(candidate) else "pythonw"


def kill_process(pid, run=subprocess.run):
    run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, creationflags=CREATE_NO_WINDOW)


def is_alert_image(image):
    return image in ALERT_IMAGES


def powershell_alert_command(script, message, cfg):
    args = ["powershell", "-STA", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
            "-File", script, "-Label", "Teams", "-MessageB64", b64(message),
            "-HeadB64", b64(cfg["headline"]), "-ColorHex", cfg["color"],
            "-DarkenEveryMin", str(cfg["darken_minutes"])]
    if not cfg["beep"]:
        args.append("-NoBeep")
    return args


def lnk_writer(target, arguments, cwd, icon="", run=subprocess.run):
    """create(path) for ShortcutFile: a Windows .lnk via the WScript.Shell COM object."""
    def create(path):
        ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK);"
              "$s.TargetPath=$env:TGT;$s.Arguments=$env:ARGS;$s.WorkingDirectory=$env:DIR;"
              "if($env:ICO){$s.IconLocation=$env:ICO};$s.Save()")
        env = dict(os.environ, LNK=path, TGT=target, ARGS=arguments, DIR=cwd, ICO=icon)
        run(["powershell", "-NoProfile", "-Command", ps], env=env, creationflags=CREATE_NO_WINDOW)
    return create


def shell_open(target, startfile=getattr(os, "startfile", None)):
    startfile(target)
