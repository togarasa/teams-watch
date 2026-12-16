"""Captures the screenshots for docs/user-guide.md from the REAL app, using a demo folder for every
path (settings, log, alert markers, Startup shortcut), so no personal data ends up in the docs and the
running watcher is not affected. Run: .venv\\Scripts\\python.exe docs\\tools\\capture_screens.py [--no-alert]
Shows the real alert for 4 seconds."""
import base64
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MEDIA = os.path.join(ROOT, "docs", "media")
sys.path.insert(0, ROOT)
ctypes.windll.user32.SetProcessDPIAware()
DEMO_PHONE = "+493023125000"   # Berlin 030 23125 xxx: range reserved for film/TV, belongs to nobody
DWMWA_EXTENDED_FRAME_BOUNDS = 9

from teamswatch import bootstrap  # noqa: E402

PS_CAPTURE = (
    "Add-Type -AssemblyName System.Drawing,System.Windows.Forms;"
    "$x,$y,$w,$h,$f,$maxw=$args;$x=[int]$x;$y=[int]$y;$w=[int]$w;$h=[int]$h;$maxw=[int]$maxw;"
    "$b=New-Object Drawing.Bitmap $w,$h;$g=[Drawing.Graphics]::FromImage($b);"
    "$g.CopyFromScreen($x,$y,0,0,$b.Size);"
    "if($w -gt $maxw){$s=$maxw/$w;$o=New-Object Drawing.Bitmap ([int]($w*$s)),([int]($h*$s));"
    "$g2=[Drawing.Graphics]::FromImage($o);$g2.InterpolationMode='HighQualityBicubic';"
    "$g2.DrawImage($b,0,0,$o.Width,$o.Height);$b=$o};$b.Save($f)")


def capture(x, y, w, h, name, max_width=10000):
    path = os.path.join(MEDIA, name)
    subprocess.run(["powershell", "-NoProfile", "-Command", "& {" + PS_CAPTURE + "}",
                    str(x), str(y), str(w), str(h), path, str(max_width)], check=True)
    print("saved", path)


def window_bounds(hwnd):
    """Exact visible frame of a window (without the invisible resize border)."""
    rect = wintypes.RECT()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS,
                                               ctypes.byref(rect), ctypes.sizeof(rect))
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def demo_home():
    home = tempfile.mkdtemp(prefix="teamswatch_demo_")
    shutil.copy(os.path.join(ROOT, "blue_alert.ps1"), home)   # its alert marker lands in the demo folder
    demo = {"wa_enabled": True, "wa_phone": DEMO_PHONE, "wa_apikey": "123456", "quiet_enabled": True}
    with open(os.path.join(home, "config.json"), "w", encoding="utf-8") as f:
        json.dump(demo, f)
    with open(os.path.join(home, "teams_watch_payloads.log"), "w", encoding="utf-8") as f:
        for i, (kind, alert, text) in enumerate([
                ("group", False, "QA Team - Bob: deploy done"),
                ("meeting", False, "Daily starts in 5 min"),
                ("direct", True, "Anna Example - can you check the report?"),
                ("mention", True, "Bob mentioned you in QA Team")]):
            f.write(f"2026-12-16 10:1{i}:00 id={100 + i} kind={kind} alert={alert} text={text!r}\n  <toast/>\n")
    return home


def demo_env(home):
    """Every OS location (Startup folder, Desktop, notification DB) points into the demo folder."""
    return {"APPDATA": home, "LOCALAPPDATA": home, "USERPROFILE": home, "HOME": home, "XDG_CONFIG_HOME": home}


def white_backdrop(window):
    """A plain white window behind the settings window: rounded corners and any gap show white,
    never the user's real screen."""
    import tkinter as tk
    backdrop = tk.Toplevel(window, bg="white")
    backdrop.overrideredirect(True)
    backdrop.geometry("1000x1400+0+0")
    backdrop.attributes("-topmost", True)
    return backdrop


def settings_window(home):
    window = bootstrap.run_gui([], paths=bootstrap.Paths(home=home, temp=home), mainloop=False, env=demo_env(home))
    backdrop = white_backdrop(window)
    window.geometry("+40+40")
    window.attributes("-topmost", True)
    window.lift(backdrop)
    for _ in range(30):
        window.update()
        time.sleep(0.05)
    hwnd = int(window.wm_frame(), 16)
    capture(*window_bounds(hwnd), "settings-window.png")
    backdrop.destroy()
    window.destroy()


def alert_screen(home):
    b64 = lambda text: base64.b64encode(text.encode("utf-8")).decode("ascii")
    proc = subprocess.Popen(["powershell", "-STA", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                             os.path.join(home, "blue_alert.ps1"),
                             "-MessageB64", b64("Direct message: Anna Example - can you check the report?"),
                             "-HeadB64", b64("NEW TEAMS MESSAGE"), "-AutoOkAfterMs", "4000", "-NoBeep"])
    markers = os.path.join(home, "alerts")
    deadline = time.time() + 15
    while time.time() < deadline and not (os.path.isdir(markers) and os.listdir(markers)):
        time.sleep(0.1)                      # blue_alert.ps1 writes its marker once its windows exist
    time.sleep(0.8)
    w, h = ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)
    frames = []
    try:
        for i in range(4):                   # the alert flashes every 0.5 s: keep the bright frame
            name = f"alert-frame{i}.png"
            capture(0, 0, w, h, name, max_width=1280)
            frames.append((blue_level(os.path.join(MEDIA, name)), name))
            time.sleep(0.23)
        level, best = max(frames, key=lambda frame: frame[0][2])   # brightest blue
        if not is_alert_blue(level):         # never keep a picture of the real screen
            raise RuntimeError(f"no alert on screen (pixel {level}) - nothing saved")
        os.replace(os.path.join(MEDIA, best), os.path.join(MEDIA, "alert-screen.png"))
    finally:
        for _, name in frames:
            if os.path.exists(os.path.join(MEDIA, name)):
                os.remove(os.path.join(MEDIA, name))
        proc.wait(timeout=30)


def is_alert_blue(level):
    r, g, b = level
    return b >= 180 and r <= 40 and g <= 140      # the alert's #005AFF in its bright phase


def blue_level(path):
    """(R, G, B) of a background pixel; sorts the bright phase of the flash first by blue."""
    ps = ("Add-Type -AssemblyName System.Drawing;$b=[Drawing.Bitmap]::FromFile($args[0]);"
          "$p=$b.GetPixel(20,300);$b.Dispose();\"$($p.B) $($p.R) $($p.G)\"")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", "& {" + ps + "}", path],
                         capture_output=True, text=True).stdout.split()
    b, r, g = (int(v) for v in (out + ["0", "0", "0"])[:3])
    return r, g, b


if __name__ == "__main__":
    os.makedirs(MEDIA, exist_ok=True)
    demo = demo_home()
    try:
        settings_window(demo)
        if "--no-alert" not in sys.argv:
            alert_screen(demo)
    finally:
        shutil.rmtree(demo, ignore_errors=True)
