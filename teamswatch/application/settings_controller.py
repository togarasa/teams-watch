"""Everything the settings window can do, without any UI code."""
from dataclasses import dataclass

from . import ports
from ..domain import settings as settings_rules

TEST_ALERT_TEXT = "Test: Direct message: Anna Example - can you check the report?"
TEST_WHATSAPP_TEXT = "Teams watcher test - WhatsApp works."
CALLMEBOT_HELP_URL = "https://www.callmebot.com/blog/free-api-whatsapp-messages/"
RECENT_COUNT = 7


@dataclass
class ControllerDeps:
    settings: ports.SettingsStore
    alert: ports.AlertScreen
    messenger: ports.Messenger
    watcher: ports.WatcherControl
    autostart: ports.Autostart
    events: ports.EventLog
    opener: ports.Opener


class SettingsController:
    def __init__(self, deps: ControllerDeps):
        self.d = deps

    def load(self):
        return self.d.settings.load()

    def save(self, raw):
        """Validate and store; raises settings_rules.SettingsError with a message for the user."""
        cfg = settings_rules.validate(raw)
        self.d.settings.save(cfg)
        return cfg

    def test_alert(self, raw):
        """Returns False (and shows nothing) while an alert is already on screen."""
        cfg = self.save(raw)
        if self.d.alert.is_open():
            return False
        self.d.alert.show(TEST_ALERT_TEXT, cfg)
        return True

    def test_whatsapp(self, raw):
        cfg = self.save(raw)
        if not cfg["wa_phone"] or not cfg["wa_apikey"].strip():
            return False, "phone number or API key missing"
        ok, info = self.d.messenger.send(TEST_WHATSAPP_TEXT, cfg["wa_phone"], cfg["wa_apikey"])
        return ok, info or ("sent" if ok else "failed")

    # ------------------------------------------------------------------ watcher process
    def watcher_pid(self):
        return self.d.watcher.running_pid()

    def toggle_watcher(self, read_raw):
        """Stop the running watcher, or save the settings and start it.
        `read_raw` is called only when starting, so a half-typed form never blocks Stop.
        Returns 'stopped', 'stop failed' or 'started'."""
        pid = self.d.watcher.running_pid()
        if pid:
            return "stopped" if self.d.watcher.stop(pid) else "stop failed"
        self.save(read_raw())
        self.d.watcher.start()
        return "started"

    def start_watcher_if_stopped(self):
        if not self.d.watcher.running_pid():
            self.d.watcher.start()

    # ------------------------------------------------------------------ misc
    def autostart_enabled(self):
        return self.d.autostart.is_enabled()

    def set_autostart(self, on):
        (self.d.autostart.enable if on else self.d.autostart.disable)()
        return self.d.autostart.is_enabled()

    def recent_events(self):
        return self.d.events.recent(RECENT_COUNT)

    def open_log(self):
        self.d.opener.open(self.d.events.location())

    def open_whatsapp_help(self):
        self.d.opener.open(CALLMEBOT_HELP_URL)
