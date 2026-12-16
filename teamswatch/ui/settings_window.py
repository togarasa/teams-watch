"""Settings window. All decisions live in the SettingsController; this module only shows and collects."""
import tkinter as tk
from tkinter import colorchooser, messagebox, ttk

from ..domain.settings import SettingsError

TITLE = "Teams watcher - settings"
OK_COLOR, ERROR_COLOR, BUSY_COLOR = "#0a6", "#c00", "#06c"
REFRESH_MS, STATUS_MS, AFTER_TOGGLE_MS = 3000, 2500, 1500
PAD = {"padx": 8, "pady": 3}
KIND_CHOICES = [
    ("alert_direct", "Direct 1:1 chat messages"),
    ("alert_mention", "@mentions of me (group chats, channels, meeting chats)"),
    ("alert_group", "Every group chat / channel message"),
    ("alert_meeting", "Teams meeting reminders / meeting chats"),
    ("alert_other", "Everything else from Teams (reactions, calls, ...)"),
    ("alert_chat", "Teams messages whose chat type is unknown (macOS / Linux)"),
]


class SettingsWindow(tk.Tk):
    def __init__(self, controller, dialogs=messagebox, color_dialog=colorchooser):
        super().__init__()
        self.controller, self.dialogs, self.color_dialog = controller, dialogs, color_dialog
        self.title(TITLE)
        self.resizable(False, False)
        self.cfg = controller.load()
        self.v = {}
        self._build_kinds(self._frame("Alert me for", 0))
        self._build_filters(self._frame("Filters (comma separated)", 1))
        self._build_look(self._frame("Alert screen", 2))
        self._build_timing(self._frame("Timing", 3))
        self._build_whatsapp(self._frame("WhatsApp message to my phone (CallMeBot)", 4))
        self._build_buttons(5)
        self._build_recent(self._frame("Latest Teams notifications seen", 6))
        self.refresh()

    # ------------------------------------------------------------------ building blocks
    def _frame(self, text, row):
        frame = ttk.LabelFrame(self, text=text)
        frame.grid(row=row, column=0, sticky="nsew", **PAD)
        return frame

    def _var(self, key, kind=tk.StringVar):
        self.v[key] = kind(value=self.cfg[key])
        return self.v[key]

    def _check(self, parent, key, text, row, column=0, span=4):
        ttk.Checkbutton(parent, text=text, variable=self._var(key, tk.BooleanVar)).grid(
            row=row, column=column, columnspan=span, sticky="w", padx=6)

    def _spin(self, parent, key, row, low, high, step=1, kind=tk.IntVar):
        ttk.Spinbox(parent, from_=low, to=high, increment=step, width=6,
                    textvariable=self._var(key, kind)).grid(row=row, column=1, sticky="w", padx=6)

    @staticmethod
    def _label(parent, text, row, column=0, gray=False, **grid):
        ttk.Label(parent, text=text, foreground="gray" if gray else "").grid(
            row=row, column=column, sticky=grid.pop("sticky", "w"), padx=6, **grid)

    def _build_kinds(self, f):
        for row, (key, text) in enumerate(KIND_CHOICES):
            self._check(f, key, text, row)
        self._label(f, "Outlook calendar reminders are never alerted.", len(KIND_CHOICES), gray=True, pady=(2, 4))

    def _build_filters(self, f):
        for row, (key, text) in enumerate([("mention_words", "Mention words"),
                                           ("ignore_senders", "Ignore senders / words"),
                                           ("teams_app_words", "Teams apps (Linux)")]):
            self._label(f, text, row)
            ttk.Entry(f, textvariable=self._var(key), width=58).grid(row=row, column=1, sticky="w", padx=6, pady=2)

    def _build_look(self, f):
        self._label(f, "Colour", 0)
        self._var("color")
        self.swatch = tk.Label(f, width=6, bg=self.cfg["color"], relief="ridge")
        self.swatch.grid(row=0, column=1, sticky="w", padx=6)
        ttk.Button(f, text="Choose...", command=self.pick_color).grid(row=0, column=2, sticky="w")
        self._label(f, "Headline", 1)
        ttk.Entry(f, textvariable=self._var("headline"), width=30).grid(
            row=1, column=1, columnspan=3, sticky="w", padx=6, pady=2)
        self._label(f, "Darker every (min)", 2)
        self._spin(f, "darken_minutes", 2, 0.5, 120, 0.5, tk.DoubleVar)
        self._check(f, "show_text", "Show sender + message text", 3, span=3)
        self._check(f, "beep", "Beep", 4, span=3)

    def _build_timing(self, f):
        self._label(f, "Check every (s)", 0)
        self._spin(f, "poll_seconds", 0, 1, 300)
        self._check(f, "quiet_enabled", "Quiet hours from", 1, span=1)
        ttk.Entry(f, textvariable=self._var("quiet_from"), width=6).grid(row=1, column=1, sticky="w", padx=6)
        ttk.Label(f, text="to").grid(row=1, column=2)
        ttk.Entry(f, textvariable=self._var("quiet_to"), width=6).grid(row=1, column=3, sticky="w", padx=6)
        self._check(f, "log_payloads", "Log every Teams notification (local file)", 2)
        self.autostart = tk.BooleanVar(value=self.controller.autostart_enabled())
        ttk.Checkbutton(f, text="Start watcher when I log in", variable=self.autostart,
                        command=self.toggle_autostart).grid(row=3, column=0, columnspan=4, sticky="w", padx=6)
        self._label(f, "Wait before alert (s)", 4)
        self._spin(f, "grace_seconds", 4, 0, 3600, 5)
        self._label(f, "no alert if I reacted meanwhile (0 = alert at once)", 4, column=2, gray=True, columnspan=3)
        self._check(f, "skip_if_teams_front", "Count 'Teams window in front' as reacted", 5)

    def _build_whatsapp(self, f):
        self._check(f, "wa_enabled", "Send me a WhatsApp", 0, span=2)
        link = ttk.Label(f, text="How to get the API key", foreground=BUSY_COLOR, cursor="hand2")
        link.grid(row=0, column=2, columnspan=2, sticky="e", padx=6)
        link.bind("<Button-1>", lambda e: self.controller.open_whatsapp_help())
        self._label(f, "Phone (+49...)", 1)
        ttk.Entry(f, textvariable=self._var("wa_phone"), width=18).grid(row=1, column=1, sticky="w", padx=6, pady=2)
        self._label(f, "API key", 1, column=2, sticky="e")
        ttk.Entry(f, textvariable=self._var("wa_apikey"), width=14, show="*").grid(row=1, column=3, sticky="w", padx=6)
        self._label(f, "Wait (min)", 2)
        self._spin(f, "wa_delay_minutes", 2, 0, 1440, 1, tk.DoubleVar)
        self._label(f, "0 = at once; else only if the alert is still not clicked away", 2, column=2,
                    gray=True, columnspan=2)
        self._check(f, "wa_include_text", "Include sender + message text (leaves the PC via CallMeBot)", 3, span=3)
        ttk.Button(f, text="Send test", command=self.test_whatsapp).grid(row=3, column=3, sticky="e", padx=6, pady=2)

    def _build_buttons(self, row):
        bar = ttk.Frame(self)
        bar.grid(row=row, column=0, sticky="ew", **PAD)
        ttk.Button(bar, text="Save", command=self.save).pack(side="left")
        ttk.Button(bar, text="Test alert", command=self.test_alert).pack(side="left", padx=4)
        self.run_btn = ttk.Button(bar, text="Start watcher", command=self.toggle_watcher)
        self.run_btn.pack(side="left", padx=4)
        ttk.Button(bar, text="Open log", command=self.controller.open_log).pack(side="left", padx=4)
        self.status = ttk.Label(bar, text="")
        self.status.pack(side="right")

    def _build_recent(self, f):
        self.recent = tk.Text(f, width=78, height=7, state="disabled", font=("Consolas", 8))
        self.recent.pack(padx=4, pady=4)

    # ------------------------------------------------------------------ actions
    def collect(self):
        """Raw values from the widgets (tk raises TclError for text in a number field)."""
        try:
            return {key: var.get() for key, var in self.v.items()}
        except (tk.TclError, ValueError, OverflowError) as error:   # "x", "inf" in a number field
            raise SettingsError(f"please enter a valid number ({error})") from error

    def _guarded(self, action):
        """Run action(raw); show a SettingsError to the user. Returns the action's result or None."""
        try:
            return action(self.collect())
        except SettingsError as error:
            self.dialogs.showerror("Teams watcher", str(error))
            return None

    def save(self):
        cfg = self._guarded(self.controller.save)
        if cfg is not None:
            self.cfg = cfg
            self.flash("Saved - applies within one check.")
        return cfg is not None

    def test_alert(self):
        if self._guarded(self.controller.test_alert) is False:
            self.flash("An alert is already open - close it first.")

    def test_whatsapp(self):
        self.status.configure(text="Sending WhatsApp...", foreground=BUSY_COLOR)
        self.update_idletasks()   # redraw only; update() inside a handler re-enters the event loop (hangs on macOS)
        result = self._guarded(self.controller.test_whatsapp)
        if result is not None:
            ok, info = result
            (self.dialogs.showinfo if ok else self.dialogs.showerror)("WhatsApp test", info)
        self.refresh_status()

    def toggle_watcher(self):
        try:
            result = self.controller.toggle_watcher(self.collect)
        except SettingsError as error:
            self.dialogs.showerror("Teams watcher", str(error))
            return
        if result == "stop failed":
            self.dialogs.showerror("Teams watcher", "The watcher could not be stopped.")
        self.after(AFTER_TOGGLE_MS, self.refresh_status)

    def toggle_autostart(self):
        on = self.controller.set_autostart(self.autostart.get())
        self.autostart.set(on)
        self.flash("Autostart " + ("on" if on else "off"))

    def pick_color(self):
        chosen = self.color_dialog.askcolor(color=self.v["color"].get(), title="Alert colour")[1]
        if chosen:
            self.v["color"].set(chosen.upper())
            self.swatch.configure(bg=chosen)

    # ------------------------------------------------------------------ status
    def flash(self, text):
        self.status.configure(text=text, foreground=OK_COLOR)
        self.after(STATUS_MS, self.refresh_status)

    def refresh_status(self):
        pid = self.controller.watcher_pid()
        self.status.configure(text=f"Watcher running (pid {pid})" if pid else "Watcher stopped",
                              foreground=OK_COLOR if pid else ERROR_COLOR)
        self.run_btn.configure(text="Stop watcher" if pid else "Start watcher")

    def refresh(self):
        self.refresh_status()
        lines = self.controller.recent_events()
        self.recent.configure(state="normal")
        self.recent.delete("1.0", "end")
        self.recent.insert("end", "\n".join(lines) or "(none yet)")
        self.recent.configure(state="disabled")
        self.after(REFRESH_MS, self.refresh)
