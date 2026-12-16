"""The watch loop: read Teams notifications, decide, alert, and send the WhatsApp if still needed."""
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from . import ports
from ..domain import policy
from ..domain.classification import classify
from ..domain.model import PendingHit

START_RETRY_SECONDS = 10


@dataclass
class WatchDeps:
    source: ports.NotificationSource
    alert: ports.AlertScreen
    messenger: ports.Messenger
    settings: ports.SettingsStore
    foreground: ports.Foreground
    events: ports.EventLog
    clock: ports.Clock
    log: Callable[..., None]


class WatchService:
    def __init__(self, deps: WatchDeps):
        self.d = deps
        self.seen = set()
        self.waiting: List[PendingHit] = []
        # (due time, text, alert_failed): if the alert could not be shown, the WhatsApp goes out anyway
        self.pending_whatsapp: Optional[Tuple[float, str, bool]] = None

    # ------------------------------------------------------------------ lifecycle
    def start(self):
        """Remember the toasts that are already there; retry until the store can be read."""
        while True:
            try:
                self.seen = set(self.d.source.read().ids)
                break
            except Exception as error:  # store missing or locked at logon
                self.d.log("read failed at start, retrying:", error)
                self.d.clock.sleep(START_RETRY_SECONDS)
        self.d.log(f"watching Teams ({len(self.seen)} old notifications skipped)")

    def run(self, polls=None):
        """Poll forever (or `polls` times, for tests)."""
        self.start()
        cfg = self.d.settings.load()
        count = 0
        while polls is None or count < polls:
            self.d.clock.sleep(cfg["poll_seconds"])
            try:   # never die in the background: log and go on
                cfg = self.d.settings.load()   # after the sleep, so a save applies at the next check
                self.poll_once(cfg)
            except Exception as error:
                self.d.log("poll failed:", repr(error))
            count += 1

    def close(self):
        self.d.source.close()

    # ------------------------------------------------------------------ one poll
    def poll_once(self, cfg):
        self._send_due_whatsapp(cfg)
        try:
            snapshot = self.d.source.read()
        except Exception as error:  # DB busy while copying etc.: try again next poll
            self.d.log("read failed:", error)
            return
        front_now = bool(cfg["skip_if_teams_front"]) and self.d.foreground.teams_in_front()
        self._collect_new(snapshot, cfg, front_now)
        hits = self._due_hits(snapshot, cfg, front_now)
        if hits:
            self._alert(hits[-1], cfg)

    def _send_due_whatsapp(self, cfg):
        if not self.pending_whatsapp or self.d.clock.time() < self.pending_whatsapp[0]:
            return
        _, text, alert_failed = self.pending_whatsapp
        self.pending_whatsapp = None
        if not cfg["wa_enabled"]:
            return
        if not alert_failed and cfg["wa_delay_minutes"] > 0 and not self.d.alert.is_open():
            self.d.log("alert was clicked away in time, no WhatsApp")
            return
        self.d.log("WhatsApp:", *self.d.messenger.send(text, cfg["wa_phone"], cfg["wa_apikey"]))

    def _collect_new(self, snapshot, cfg, front_now):
        # forget ids that are gone: Windows reuses them after a reset
        self.seen &= snapshot.ids | {h.toast_id for h in self.waiting}
        for toast in snapshot.toasts:
            if toast.id in self.seen:
                continue
            self.seen.add(toast.id)
            kind = classify(toast.link, toast.text, cfg["mention_words"])
            wanted = policy.is_wanted(kind, toast.text, cfg)
            self._record(toast, kind, wanted, cfg["log_payloads"])
            self.d.log(f"toast {toast.id}: {kind} alert={wanted} - {toast.text}")
            if wanted:
                self.waiting.append(PendingHit(toast.id, kind, toast.text,
                                               self.d.clock.time() + cfg["grace_seconds"],
                                               snapshot.badge, front_now))

    def _record(self, toast, kind, wanted, enabled):
        try:
            self.d.events.record(toast, kind, wanted, enabled)
        except OSError as error:  # e.g. log file locked by an editor
            self.d.log("event log write failed:", error)

    def _due_hits(self, snapshot, cfg, front_now):
        now = self.d.clock.time()
        due = [h for h in self.waiting if now >= h.due]
        self.waiting = [h for h in self.waiting if now < h.due]
        hits = []
        for hit in due:
            why = policy.reaction(hit, snapshot, front_now, cfg["skip_if_teams_front"]) \
                if cfg["grace_seconds"] > 0 else ""
            if why:
                self.d.log(f"toast {hit.toast_id}: no alert, you reacted ({why})")
            else:
                hits.append(hit)
        return hits

    def _alert(self, hit, cfg):
        if policy.in_quiet_hours(cfg, self.d.clock.now()):
            self.d.log("quiet hours, no alert")
            return
        alert_failed = not self._show_alert(hit, cfg)
        if cfg["wa_enabled"] and self.pending_whatsapp is None:
            text = policy.whatsapp_message(hit.kind, hit.text, cfg["wa_include_text"], self.d.clock.now())
            self.pending_whatsapp = (self.d.clock.time() + 60 * cfg["wa_delay_minutes"], text, alert_failed)

    def _show_alert(self, hit, cfg):
        """False only if the alert could not be started (then the WhatsApp is the only signal)."""
        if self.d.alert.is_open():
            self.d.log("alert already open, no second one")
            return True
        message = policy.alert_message(hit.kind, hit.text, cfg["show_text"])
        try:
            self.d.alert.show(message, cfg)
        except Exception as error:   # e.g. PowerShell missing
            self.d.log("alert failed:", repr(error))
            return False
        self.d.log("ALERT:", message)
        return True
