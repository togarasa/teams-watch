"""Decisions: is a toast wanted, did the user react, is it quiet time, what do the alert and WhatsApp say."""
import re

from .classification import words
from .model import LABEL
from .settings import as_time


def is_wanted(kind, text, cfg):
    """Alert for this kind (per settings), unless the text contains an ignored sender or word."""
    if not cfg.get(f"alert_{kind}", False):
        return False
    return not any(w in text.lower() for w in words(cfg.get("ignore_senders", "")))


def in_quiet_hours(cfg, now):
    """`now` is a datetime. A window over midnight (18:00-08:00) works; equal or unusable times = off."""
    if not cfg.get("quiet_enabled"):
        return False
    start, end = as_time(cfg.get("quiet_from"), ""), as_time(cfg.get("quiet_to"), "")
    if not start or not end or start == end:
        return False
    clock = now.strftime("%H:%M")
    return start <= clock < end if start < end else (clock >= start or clock < end)


def reaction(hit, snapshot, teams_in_front_now, skip_if_teams_front):
    """Why the user already reacted to `hit` (a PendingHit), or '' if they did not."""
    if hit.toast_id not in snapshot.ids:
        return "notification clicked / cleared"
    if hit.badge_at_arrival and snapshot.badge == 0:   # reading only an older chat leaves it > 0
        return f"unread count went to 0 (was {hit.badge_at_arrival})"
    if skip_if_teams_front and (hit.teams_in_front_at_arrival or teams_in_front_now):
        return "Teams window in front"
    return ""


def alert_message(kind, text, show_text):
    return f"{LABEL[kind]}: {text}" if show_text and text else f"{LABEL[kind]} in Microsoft Teams."


def whatsapp_message(kind, text, include_text, now):
    """By default no sender or message text leaves the PC."""
    if include_text and text:
        return f"Teams - {LABEL[kind]}: {text}"
    return f"Teams - {LABEL[kind]} at {now.strftime('%H:%M')}"


def whatsapp_accepted(response_text):
    """CallMeBot answers with HTML; success = 'Message queued/sent' without an error word."""
    low = response_text.lower()
    return bool(re.search(r"message\s+(queued|sent)", low)) and not re.search(
        r"not\s+(queued|sent)|error|invalid", low)
