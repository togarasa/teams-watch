"""The tkinter alert window (macOS / Linux): pure colour/time helpers and the window, hidden."""
import tkinter as tk

from conftest import make_tk

import pytest

from teamswatch.ui import alert_window as aw


@pytest.mark.parametrize("color,factor,want", [("#005AFF", 1, "#005AFF"), ("#005AFF", 0.5, "#002D7F"),
                                               ("#FFFFFF", 0, "#000000"), ("#FFFFFF", 2, "#FFFFFF"),
                                               ("#FFFFFF", -1, "#000000")])
def test_shade(color, factor, want):
    assert aw.shade(color, factor) == want


@pytest.mark.parametrize("elapsed,darken,on,want", [(0, 3, True, 1.0), (0, 3, False, aw.DIM), (180, 3, True, 0.8),
                                                    (360, 3, True, 0.8 ** 2), (99999, 3, True, aw.FLOOR),
                                                    (500, 0, True, 1.0)])
def test_brightness(elapsed, darken, on, want):
    assert aw.brightness(elapsed, darken, on) == pytest.approx(want)


def test_age_text():
    assert aw.age_text(0, 125).endswith("(2 min ago) - click anywhere to close")


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


@pytest.fixture
def alert():
    root = make_tk()
    root.withdraw()
    closed, clock = [], Clock()
    window = aw.AlertWindow(root, [(0, 0, 400, 300)], "Anna - hi", "NEW TEAMS MESSAGE", "#005AFF", 3, True,
                            lambda: closed.append(1), clock=clock, wall=lambda: 0)
    bells = []
    root.bell = lambda: bells.append(1)
    window.closed_calls, window.test_clock, window.bells = closed, clock, bells
    yield window
    if not window.closed:
        window.close()


def test_window_layout(alert):
    win, labels = alert.views[0]
    assert [l.cget("text") for l in labels[:2]] == ["NEW TEAMS MESSAGE", "Anna - hi"]
    assert win.cget("bg") == "#005AFF" and win.overrideredirect()


def test_tick_flashes_darkens_and_beeps(alert):
    alert.tick()                                        # tick 1: off-phase
    win, labels = alert.views[0]
    assert win.cget("bg") == aw.shade("#005AFF", aw.DIM) and "0 min ago" in labels[2].cget("text")
    alert.test_clock.t += 180
    alert.tick()                                        # tick 2: on-phase, one step darker
    assert win.cget("bg") == aw.shade("#005AFF", 0.8)
    for _ in range(20):
        alert.tick()
    assert len(alert.bells) == aw.BEEPS


def test_no_beep_when_off(alert):
    alert.beep = False
    alert.tick()
    assert alert.bells == []


def test_click_closes_once(alert):
    alert.close()
    alert.close()
    alert.tick()                                        # after closing: nothing happens
    assert alert.closed_calls == [1]


def test_show_and_auto_close(alert):
    alert.show(auto_close_ms=1)
    alert.root.after(50, lambda: None)
    for _ in range(50):
        if alert.closed:
            break
        alert.root.update()
        __import__("time").sleep(0.01)
    assert alert.closed


def test_default_screen_when_none_known():
    root = make_tk()
    root.withdraw()
    window = aw.AlertWindow(root, [], "x", "y", "#005AFF", 3, False, lambda: None)
    assert len(window.views) == 1
    window.close()


def test_negative_monitor_positions_stay_negative():
    root = make_tk()
    root.withdraw()
    window = aw.AlertWindow(root, [(-300, -50, 200, 100)], "x", "y", "#005AFF", 3, False, lambda: None)
    win = window.views[0][0]
    win.update_idletasks()
    assert win.geometry().endswith("+-300+-50")
    window.close()
