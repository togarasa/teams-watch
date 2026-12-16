"""Full-screen flashing alert for macOS and Linux (Windows uses blue_alert.ps1, same look and rules):
one borderless window per monitor; a click anywhere or Enter / Esc / Space closes all of them;
it flashes, and gets one step darker every `darken_minutes`."""
import time
import tkinter as tk

FLASH_MS = 500
DIM, FLOOR, STEP = 0.45, 0.15, 0.8
BEEPS = 5
CLOSE_KEYS = ("<Return>", "<Escape>", "<space>", "<KP_Enter>")


def shade(color, factor):
    """'#005AFF' scaled by factor (0..1)."""
    factor = max(0.0, min(1.0, factor))
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return "#{:02X}{:02X}{:02X}".format(int(r * factor), int(g * factor), int(b * factor))


def brightness(elapsed_seconds, darken_minutes, flash_on):
    """Darker by STEP per interval (never below FLOOR); the off-phase of the flash is dimmer."""
    steps = int(elapsed_seconds // (60 * darken_minutes)) if darken_minutes > 0 else 0
    return max(FLOOR, STEP ** steps) * (1.0 if flash_on else DIM)


def age_text(started_wall, elapsed_seconds):
    return "Arrived {} ({} min ago) - click anywhere to close".format(
        time.strftime("%H:%M", time.localtime(started_wall)), int(elapsed_seconds // 60))


class AlertWindow:
    def __init__(self, root, screens, message, headline, color, darken_minutes, beep, on_close,
                 clock=time.monotonic, wall=time.time):
        self.root, self.color, self.darken_minutes, self.beep = root, color, darken_minutes, beep
        self.on_close, self.clock = on_close, clock
        self.started, self.started_wall, self.ticks, self.closed = clock(), wall(), 0, False
        screens = screens or [(0, 0, root.winfo_screenwidth(), root.winfo_screenheight())]
        self.views = [self._view(screen, message, headline) for screen in screens]
        root.withdraw()

    def _view(self, screen, message, headline):
        x, y, w, h = screen
        win = tk.Toplevel(self.root, bg=self.color, cursor="hand2")
        win.overrideredirect(True)
        win.geometry(f"{w}x{h}+{x}+{y}")   # "+-300", never "-300": Tk reads that from the right edge
        win.attributes("-topmost", True)
        scale = min(h, w * 0.6)
        labels = [tk.Label(win, text=headline, font=("Helvetica", -int(max(22, min(150, scale / 7))), "bold")),
                  tk.Label(win, text=message, font=("Helvetica", -int(max(15, min(60, scale / 18))), "bold"),
                           wraplength=int(w * 0.9)),
                  tk.Label(win, text="", font=("Helvetica", -int(max(14, min(32, scale / 30)))))]
        for label, expand in zip(labels, (False, True, False)):
            label.configure(fg="white", bg=self.color)
            label.pack(fill="both", expand=expand, pady=int(h * 0.06) if not expand else 0)
            label.bind("<Button-1>", self.close)
        win.bind("<Button-1>", self.close)
        for key in CLOSE_KEYS:
            win.bind(key, self.close)
        return win, labels

    def tick(self):
        """Called every FLASH_MS: flash, darken, age text, a few beeps at the start."""
        if self.closed:
            return
        self.ticks += 1
        elapsed = self.clock() - self.started
        color = shade(self.color, brightness(elapsed, self.darken_minutes, self.ticks % 2 == 0))
        for win, labels in self.views:
            win.configure(bg=color)
            for label in labels:
                label.configure(bg=color)
            labels[2].configure(text=age_text(self.started_wall, elapsed))
            win.lift()
        if self.beep and self.ticks <= 2 * BEEPS and self.ticks % 2 == 1:
            self.root.bell()
        self.root.after(FLASH_MS, self.tick)

    def show(self, auto_close_ms=0):
        for win, _ in self.views:
            win.deiconify()
        self.views[0][0].focus_force()
        self.tick()
        if auto_close_ms > 0:
            self.root.after(auto_close_ms, self.close)

    def close(self, _event=None):
        if self.closed:
            return
        self.closed = True
        self.on_close()
        self.root.destroy()
