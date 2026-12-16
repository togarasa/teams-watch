"""Application: the watch loop and the settings controller, with fake ports."""
import pytest

from conftest import (DIRECT, GROUP, MEETING, OTHER, FakeAlert, FakeAutostart, FakeClock, FakeEvents,
                      FakeForeground, FakeMessenger, FakeOpener, FakeSettings, FakeSource, FakeWatcher,
                      snap, toast)
from teamswatch.application.settings_controller import (CALLMEBOT_HELP_URL, TEST_ALERT_TEXT,
                                                         ControllerDeps, SettingsController)
from teamswatch.application.watch_service import WatchDeps, WatchService
from teamswatch.domain.settings import SettingsError

D = toast(7, "Anna - hi", DIRECT)


def arrives(at, t, badge=1, until=None):
    def timeline(now):
        if now < at:
            return snap(0)
        if until is not None and now >= until:
            return snap(badge)
        return snap(badge, t)
    return timeline


def watch(timeline, settings=None, front=lambda: False, alert_open=lambda t: False, polls=30, messenger=None):
    clock = FakeClock()
    deps = WatchDeps(source=FakeSource(timeline, clock), alert=FakeAlert(alert_open, clock),
                     messenger=messenger or FakeMessenger(), settings=FakeSettings(settings),
                     foreground=FakeForeground(front), events=FakeEvents(), clock=clock, log=lambda *a: None)
    service = WatchService(deps)
    service.run(polls=polls)
    return service, deps


def shown(deps):
    return [(t, m) for t, m, _ in deps.alert.shown]


# ================================================================== WatchService
def test_old_toasts_are_skipped():
    _, deps = watch(lambda t: snap(1, D))
    assert shown(deps) == []


def test_alert_after_grace_period():
    _, deps = watch(arrives(10, D))
    assert shown(deps) == [(40.0, "Direct message: Anna - hi")]
    assert deps.events.records == [(7, "direct", True, True)]


def test_no_alert_when_toast_clicked():
    _, deps = watch(arrives(10, D, until=20))
    assert shown(deps) == []


def test_no_alert_when_everything_read():
    _, deps = watch(lambda t: snap(0) if t < 10 else (snap(1, D) if t < 25 else snap(0, D)))
    assert shown(deps) == []


def test_reading_older_chat_does_not_suppress():
    _, deps = watch(lambda t: snap(2) if t < 10 else (snap(3, D) if t < 25 else snap(2, D)))
    assert len(shown(deps)) == 1


def test_no_alert_when_teams_in_front():
    _, deps = watch(arrives(10, D), front=lambda: True)
    assert shown(deps) == []


def test_teams_front_ignored_when_switched_off():
    _, deps = watch(arrives(10, D), settings={"skip_if_teams_front": False}, front=lambda: True)
    assert len(shown(deps)) == 1


def test_grace_zero_alerts_at_once_even_if_front():
    _, deps = watch(arrives(10, D), settings={"grace_seconds": 0}, front=lambda: True)
    assert shown(deps) == [(10.0, "Direct message: Anna - hi")]


def test_unwanted_kinds_and_ignored_senders():
    toasts = [toast(1, "QA - Bob", GROUP), toast(2, "Daily", MEETING), toast(3, "Carl liked", OTHER),
              toast(4, "Spam Bot - hi", DIRECT)]
    _, deps = watch(lambda t: snap(0) if t < 10 else snap(1, *toasts),
                    settings={"ignore_senders": "spam bot", "log_payloads": False})
    assert shown(deps) == []
    assert [r[3] for r in deps.events.records] == [False] * 4      # logging switched off is passed on


def test_group_alert_when_enabled_and_text_hidden():
    _, deps = watch(arrives(10, toast(1, "QA - Bob", GROUP)), settings={"alert_group": True, "show_text": False})
    assert shown(deps) == [(40.0, "Group message in Microsoft Teams.")]


def test_newest_of_several_hits_wins_and_only_one_alert():
    many = [toast(i, f"P{i}", DIRECT) for i in range(1, 201)]
    _, deps = watch(lambda t: snap(0) if t < 10 else snap(200, *many))
    assert shown(deps) == [(40.0, "Direct message: P200")]


def test_quiet_hours_suppress_alert_and_whatsapp():
    settings = {"quiet_enabled": True, "quiet_from": "00:00", "quiet_to": "23:59", "wa_enabled": True,
                "wa_delay_minutes": 0}
    _, deps = watch(arrives(10, D), settings=settings)
    assert shown(deps) == [] and deps.messenger.sent == []


def test_survives_read_errors():
    def timeline(t):
        return OSError("db busy") if 15 <= t < 25 else arrives(10, D)(t)
    _, deps = watch(timeline)
    assert len(shown(deps)) == 1


def test_start_retries_until_db_readable():
    calls = {"n": 0}

    def timeline(t):
        calls["n"] += 1
        return OSError("no such table") if calls["n"] < 3 else snap(0)
    service, deps = watch(timeline, polls=0)
    assert deps.clock.sleeps == [10, 10] and service.seen == set()


def test_reused_toast_id_after_reset_alerts_again():
    def timeline(t):
        if t < 10:
            return snap(1, D)
        if t < 20:
            return snap(0)
        return snap(1, toast(7, "Ben - new question", DIRECT))
    _, deps = watch(timeline)
    assert [m for _, m in shown(deps)] == ["Direct message: Ben - new question"]


def test_no_second_alert_while_one_is_open():
    _, deps = watch(arrives(10, D), alert_open=lambda t: True)
    assert shown(deps) == []


def test_whatsapp_when_alert_still_open():
    settings = {"wa_enabled": True, "wa_delay_minutes": 2, "wa_phone": "+491", "wa_apikey": "k"}
    _, deps = watch(arrives(10, D), settings=settings, polls=60, alert_open=lambda t: t >= 40)
    assert deps.messenger.sent == [("Teams - Direct message at 12:00", "+491", "k")]


def test_no_whatsapp_when_alert_clicked_away():
    _, deps = watch(arrives(10, D), settings={"wa_enabled": True, "wa_delay_minutes": 2}, polls=60)
    assert len(shown(deps)) == 1 and deps.messenger.sent == []


def test_whatsapp_at_once_with_text():
    _, deps = watch(arrives(10, D), settings={"wa_enabled": True, "wa_delay_minutes": 0, "wa_include_text": True,
                                             "wa_phone": "+491", "wa_apikey": "k"})
    assert deps.messenger.sent[0][0] == "Teams - Direct message: Anna - hi"


def test_whatsapp_switched_off_while_waiting():
    clock = FakeClock()
    settings = FakeSettings({"wa_enabled": True, "wa_delay_minutes": 1})

    def timeline(t):
        if t >= 50:
            settings.values["wa_enabled"] = False      # user unticks WhatsApp before it is due
        return arrives(10, D)(t)
    deps = WatchDeps(FakeSource(timeline, clock), FakeAlert(lambda t: True, clock), FakeMessenger(), settings,
                     FakeForeground(), FakeEvents(), clock, lambda *a: None)
    WatchService(deps).run(polls=40)
    assert deps.messenger.sent == []


def test_poll_interval_comes_from_settings():
    service, deps = watch(lambda t: snap(0), settings={"poll_seconds": 7}, polls=3)
    assert deps.clock.sleeps == [7, 7, 7]


# ================================================================== SettingsController
def controller(settings=None, watcher=None, messenger=None, events=None):
    deps = ControllerDeps(settings=FakeSettings(settings), alert=FakeAlert(), messenger=messenger or FakeMessenger(),
                          watcher=watcher or FakeWatcher(), autostart=FakeAutostart(), events=events or FakeEvents(),
                          opener=FakeOpener())
    return SettingsController(deps), deps


def test_load_and_save_validates():
    c, deps = controller({"color": "#111111"})
    assert c.load()["color"] == "#111111"
    assert c.save({"poll_seconds": 9})["poll_seconds"] == 9 and deps.settings.saved
    with pytest.raises(SettingsError):
        c.save({"color": "nope"})
    assert len(deps.settings.saved) == 1


def test_test_alert_not_while_one_is_open():
    c, deps = controller()
    deps.alert.open_at = lambda t: True
    assert c.test_alert({}) is False and deps.alert.shown == []


def test_test_alert_saves_first():
    c, deps = controller()
    assert c.test_alert({"color": "#AA0000"}) is True
    assert deps.alert.shown[0][1] == TEST_ALERT_TEXT and deps.alert.shown[0][2]["color"] == "#AA0000"
    with pytest.raises(SettingsError):
        c.test_alert({"quiet_from": "99:99"})
    assert len(deps.alert.shown) == 1


def test_test_whatsapp():
    c, deps = controller()
    assert c.test_whatsapp({}) == (False, "phone number or API key missing") and deps.messenger.sent == []
    assert c.test_whatsapp({"wa_phone": "+493023125000", "wa_apikey": "k"}) == (True, "Message queued")
    c2, _ = controller(messenger=FakeMessenger((False, "")))
    assert c2.test_whatsapp({"wa_phone": "+493023125000", "wa_apikey": "k"}) == (False, "failed")
    c3, _ = controller(messenger=FakeMessenger((True, "")))
    assert c3.test_whatsapp({"wa_phone": "+493023125000", "wa_apikey": "k"}) == (True, "sent")


def test_toggle_watcher_start_and_stop():
    c, deps = controller()
    assert c.toggle_watcher(lambda: {}) == "started" and deps.watcher.started == 1 and deps.settings.saved
    deps.watcher.pid = 4242
    assert c.watcher_pid() == 4242
    assert c.toggle_watcher(lambda: {}) == "stopped" and deps.watcher.stopped == [4242]
    with pytest.raises(SettingsError):
        controller()[0].toggle_watcher(lambda: {"color": "x"})


def test_stop_does_not_read_the_form():
    c, deps = controller(watcher=FakeWatcher(pid=4242))

    def broken_form():
        raise SettingsError("please enter a valid number")
    assert c.toggle_watcher(broken_form) == "stopped" and deps.watcher.stopped == [4242]


def test_stop_failed_is_reported():
    c, deps = controller(watcher=FakeWatcher(pid=4242, stops=False))
    assert c.toggle_watcher(lambda: {}) == "stop failed" and deps.watcher.pid == 4242


def test_start_watcher_if_stopped():
    c, deps = controller()
    c.start_watcher_if_stopped()
    deps.watcher.pid = 1
    c.start_watcher_if_stopped()
    assert deps.watcher.started == 1


def test_autostart_log_and_links():
    c, deps = controller(events=FakeEvents(lines=[f"l{i}" for i in range(10)]))
    assert c.autostart_enabled() is False
    assert c.set_autostart(True) is True and c.set_autostart(False) is False
    assert c.recent_events() == [f"l{i}" for i in range(3, 10)]
    c.open_log()
    c.open_whatsapp_help()
    assert deps.opener.opened == ["events.log", CALLMEBOT_HELP_URL]


def test_whatsapp_still_scheduled_when_an_alert_is_already_open():
    settings = {"wa_enabled": True, "wa_delay_minutes": 1, "wa_phone": "+491", "wa_apikey": "k"}
    _, deps = watch(arrives(10, D), settings=settings, polls=40, alert_open=lambda t: True)
    assert shown(deps) == [] and len(deps.messenger.sent) == 1


class FlakyEvents(FakeEvents):
    def record(self, toast, kind, wanted, enabled):
        raise OSError("file in use by editor")


def test_locked_event_log_does_not_drop_the_alert():
    clock = FakeClock()
    deps = WatchDeps(FakeSource(arrives(10, D), clock), FakeAlert(clock=clock), FakeMessenger(), FakeSettings(),
                     FakeForeground(), FlakyEvents(), clock, lambda *a: None)
    WatchService(deps).run(polls=30)
    assert len(deps.alert.shown) == 1


def test_any_poll_error_is_logged_and_the_loop_goes_on():
    clock, logged = FakeClock(), []

    def broken_front():
        raise OSError("access denied")
    deps = WatchDeps(FakeSource(arrives(10, D), clock), FakeAlert(clock=clock), FakeMessenger(), FakeSettings(),
                     FakeForeground(broken_front), FakeEvents(), clock, lambda *a: logged.append(a))
    WatchService(deps).run(polls=30)
    assert any(a[0] == "poll failed:" for a in logged) and clock.t == 150


def test_failed_alert_still_sends_the_whatsapp(tmp_path=None):
    clock, logged = FakeClock(), []

    class BrokenAlert(FakeAlert):
        def show(self, message, cfg):
            raise FileNotFoundError("powershell not found")
    settings = FakeSettings({"wa_enabled": True, "wa_delay_minutes": 2, "wa_phone": "+491", "wa_apikey": "k"})
    deps = WatchDeps(FakeSource(arrives(10, D), clock), BrokenAlert(clock=clock), FakeMessenger(), settings,
                     FakeForeground(), FakeEvents(), clock, lambda *a: logged.append(a))
    WatchService(deps).run(polls=60)
    assert len(deps.messenger.sent) == 1 and any(a[0] == "alert failed:" for a in logged)


def test_saved_settings_apply_at_the_next_check():
    clock = FakeClock()
    settings = FakeSettings({"headline": "OLD"})
    used = []

    class Spy(FakeSource):
        def read(self):
            used.append((self.clock.t, settings.values["headline"]))
            return snap(0)

    class SavingClock(FakeClock):
        def sleep(self, seconds):
            super().sleep(seconds)
            if self.t == 5:
                settings.values["headline"] = "NEW"     # saved during the first sleep
    clock = SavingClock()
    loaded = []
    orig = settings.load
    settings.load = lambda: (loaded.append(clock.t), orig())[1]
    deps = WatchDeps(Spy(None, clock), FakeAlert(clock=clock), FakeMessenger(), settings, FakeForeground(),
                     FakeEvents(), clock, lambda *a: None)
    WatchService(deps).run(polls=2)
    assert loaded == [0, 5, 10]          # read right after each sleep, not before it


def test_settings_load_error_does_not_kill_the_loop():
    clock, logged = FakeClock(), []

    class BrokenSettings(FakeSettings):
        def load(self):
            if clock.t > 0:
                raise RecursionError("deep json")
            return super().load()
    deps = WatchDeps(FakeSource(lambda t: snap(0), clock), FakeAlert(clock=clock), FakeMessenger(),
                     BrokenSettings(), FakeForeground(), FakeEvents(), clock, lambda *a: logged.append(a))
    WatchService(deps).run(polls=3)
    assert clock.t == 15 and sum(a[0] == "poll failed:" for a in logged) == 3


def test_close_closes_the_source():
    clock = FakeClock()
    deps = WatchDeps(FakeSource(lambda t: snap(0), clock), FakeAlert(clock=clock), FakeMessenger(), FakeSettings(),
                     FakeForeground(), FakeEvents(), clock, lambda *a: None)
    WatchService(deps).close()
    assert deps.source.closed is True
