"""Domain: classification, settings cleaning/validation, policies. Pure functions, no fakes needed."""
import datetime

import pytest

from conftest import DIRECT, GROUP, MEETING, MENTION, OTHER, cfg, snap, toast
from teamswatch.domain import policy
from teamswatch.domain.classification import classify as classify_link, launch_of, visible_text, words


def classify(payload, text, mention_words):
    """Windows path: the link comes from the toast's launch attribute."""
    return classify_link(launch_of(payload), text, mention_words)
from teamswatch.domain.model import PendingHit, Snapshot
from teamswatch.domain.settings import DEFAULTS, SettingsError, as_bool, as_time, clean, validate

MW = DEFAULTS["mention_words"]


# ================================================================== classification
@pytest.mark.parametrize("payload,text,kind", [
    (DIRECT, "Anna - hi", "direct"),
    (GROUP, "QA Team - Bob: deploy done", "group"),
    (MENTION, "Bob mentioned you in QA Team", "mention"),
    ('<toast launch="19:abc@thread.v2"><text>Bob hat Sie erwähnt</text></toast>', "Bob hat Sie erwähnt", "mention"),
    (MEETING, "Daily starts in 5 min", "meeting"),
    ('<toast launch="msteams:/l/message/19:meeting_x@thread.v2/1"></toast>', "Daily - Bob: slides?", "meeting"),
    ('<toast launch="msteams:/l/message/19:meeting_x@thread.v2/1"></toast>', "Bob mentioned you in Daily", "mention"),
    (OTHER, "Carl liked your message", "other"),
    ("<toast><text>no launch</text></toast>", "no launch", "other"),
])
def test_classify(payload, text, kind):
    assert classify(payload, text, MW) == kind


@pytest.mark.parametrize("text", ["see my Kalender", "check the calendar",
                                  "join https://teams.microsoft.com/l/meetup-join/19:meeting_abc@thread.v2/0"])
def test_direct_message_with_meeting_words_stays_direct(text):
    payload = f'<toast launch="msteams:/l/message/19:aaa_bbb@unq.gbl.spaces/1"><text>Anna</text><text>{text}</text></toast>'
    assert classify(payload, "Anna - " + text, MW) == "direct"


def test_group_message_quoting_a_1to1_id_stays_group():
    payload = '<toast launch="msteams:/l/message/19:abc@thread.v2/1"><text>see 19:x_y@unq.gbl.spaces</text></toast>'
    assert classify(payload, "see 19:x_y@unq.gbl.spaces", MW) == "group"


def test_mention_words_only_in_visible_text():
    payload = '<toast launch="msteams:/l/message/19:abc@thread.v2/1" hint="mentioned you"><text>Bob: hi</text></toast>'
    assert classify(payload, "Bob: hi", MW) == "group"


def test_custom_mention_words_replace_defaults():
    assert classify(GROUP, "QA - Bob: @Alex please check", "Alex") == "mention"
    assert classify(MENTION, "Bob mentioned you", "Alex") == "group"


@pytest.mark.parametrize("launch,kind", [
    ("msteams:/l/message/19%3aaaa_bbb%40unq.gbl.spaces/1?context=%7b%7d", "direct"),
    ("https://teams.microsoft.com/l/message/19%3Aabc%40thread.v2/1", "group"),
    ("msteams:/l/meetup-join/19%3ameeting_xyz%40thread.v2/0", "meeting"),
    ("msteams:/l/message/19:aaa_bbb@unq.gbl.spaces/1?a=1&amp;b=2", "direct"),
    ("msteams:/l/message/19%3ameeting_xyz%40thread.v2/1", "meeting"),
])
def test_encoded_launch_links(launch, kind):
    assert classify(f'<toast launch="{launch}"><text>x</text></toast>', "Anna - hi", MW) == kind


def test_launch_of_quotes_and_absence():
    assert launch_of("<toast launch='a@unq.gbl.spaces'><text>x</text></toast>") == "a@unq.gbl.spaces"
    assert launch_of("<toast><text>x</text></toast>") == ""
    assert launch_of('<toast duration="long"\n launch="x%40y&amp;z">') == "x%40y&z"   # URL-decoding: classify()


def test_visible_text_and_words():
    assert visible_text(DIRECT) == "Anna - hi & hello"
    assert visible_text("<toast><text> </text><text>a</text></toast>") == "a"
    assert words(" A, b ,,C ") == ["a", "b", "c"] and words("") == [] and words(None) == []


# ================================================================== settings
def test_clean_defaults_for_non_dicts():
    for raw in (None, [1], "x", 42):
        assert clean(raw) == DEFAULTS


@pytest.mark.parametrize("raw,key,want", [
    ("false", "wa_include_text", False), ("False", "alert_group", False), ("true", "alert_group", True),
    ("off", "beep", False), ("", "beep", False), (1, "alert_group", True), (0, "beep", False),
    ("maybe", "beep", True), ([1], "beep", True), (None, "alert_group", False),
])
def test_bools(raw, key, want):
    assert clean({key: raw})[key] is want


@pytest.mark.parametrize("raw,want", [("5s", 5), (None, 5), ("7", 7), (7.9, 7), (0, 1), (-3, 1),
                                      (1e10, 300), (float("nan"), 5), (float("inf"), 300), (True, 1)])
def test_poll_seconds_typed_and_clamped(raw, want):                 # F3 / F4
    assert clean({"poll_seconds": raw})["poll_seconds"] == want


def test_other_fields_cleaned():
    c = clean({"color": "blue", "headline": 5, "quiet_from": "7:00", "quiet_to": "25:00",
               "darken_minutes": 0, "grace_seconds": 99999, "wa_delay_minutes": "2.5", "unknown": 1})
    assert c["color"] == "#005AFF" and c["headline"] == "NEW TEAMS MESSAGE"
    assert c["quiet_from"] == "07:00" and c["quiet_to"] == "08:00"
    assert c["darken_minutes"] == 0.5 and c["grace_seconds"] == 3600 and c["wa_delay_minutes"] == 2.5
    assert "unknown" not in c
    assert clean({"color": "#abcdef"})["color"] == "#ABCDEF"


def test_as_time_and_as_bool_helpers():
    assert as_time(" 9:05 ", "x") == "09:05" and as_time("24:00", "x") == "x" and as_time("9:60", "x") == "x"
    assert as_time(900, "x") == "x" and as_bool(2.5, False) is True


def test_validate_ok_and_clamps_small_values():
    c = validate({"poll_seconds": 0, "grace_seconds": -5, "darken_minutes": 0.1, "wa_delay_minutes": -1,
                  "wa_phone": "+49 30 2312 5000"})
    assert (c["poll_seconds"], c["grace_seconds"], c["darken_minutes"], c["wa_delay_minutes"]) == (1, 0, 0.5, 0)
    assert isinstance(c["poll_seconds"], int) and c["wa_phone"] == "+493023125000"


@pytest.mark.parametrize("raw,message", [
    ({"quiet_from": "25:00"}, "HH:MM"), ({"quiet_to": "8:00"}, "HH:MM"), ({"quiet_from": 8}, "HH:MM"),
    ({"poll_seconds": 10**10}, "at most"), ({"grace_seconds": 3601}, "at most"),
    ({"darken_minutes": 121}, "at most"), ({"wa_delay_minutes": 1441}, "at most"),
    ({"quiet_enabled": True, "quiet_from": "08:00", "quiet_to": "08:00"}, "differ"),
    ({"color": "blue"}, "colour"),
    ({"wa_enabled": True, "wa_phone": "0176 123", "wa_apikey": "1"}, "WhatsApp"),
    ({"wa_enabled": True, "wa_phone": "+493023125000", "wa_apikey": "  "}, "WhatsApp"),
])
def test_validate_rejects(raw, message):
    with pytest.raises(SettingsError, match=message):
        validate(raw)


@pytest.mark.parametrize("key", ["poll_seconds", "grace_seconds", "darken_minutes", "wa_delay_minutes"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_validate_rejects_nan_and_inf(key, value):
    with pytest.raises(SettingsError, match="must be a number"):
        validate({key: value})


def test_validate_equal_quiet_times_ok_when_off():
    assert validate({"quiet_enabled": False, "quiet_from": "08:00", "quiet_to": "08:00"})


# ================================================================== policy
@pytest.mark.parametrize("kind,text,overrides,want", [
    ("direct", "Anna - hi", {}, True), ("mention", "x", {}, True), ("group", "x", {}, False),
    ("group", "x", {"alert_group": True}, True), ("direct", "Spam Bot - hi", {"ignore_senders": "spam bot"}, False),
    ("unknown", "x", {}, False),
])
def test_is_wanted(kind, text, overrides, want):
    assert policy.is_wanted(kind, text, cfg(**overrides)) is want


def _at(h, m=0):
    return datetime.datetime(2026, 12, 16, h, m)


@pytest.mark.parametrize("frm,to,hour,quiet", [
    ("18:00", "08:00", 23, True), ("18:00", "08:00", 7, True), ("18:00", "08:00", 12, False),
    ("18:00", "08:00", 8, False), ("18:00", "08:00", 18, True), ("12:00", "13:00", 12, True),
    ("12:00", "13:00", 13, False), ("12:00", "13:00", 9, False), ("7:00", "9:30", 8, True),
    ("08:00", "08:00", 8, False), ("bad", "08:00", 7, False), ("18:00", "", 19, False),
])
def test_quiet_hours(frm, to, hour, quiet):
    assert policy.in_quiet_hours(cfg(quiet_enabled=True, quiet_from=frm, quiet_to=to), _at(hour)) is quiet


def test_quiet_hours_off():
    assert policy.in_quiet_hours(cfg(quiet_enabled=False), _at(23)) is False


def hit(**kw):
    values = dict(toast_id=1, kind="direct", text="x", due=0, badge_at_arrival=2, teams_in_front_at_arrival=False)
    values.update(kw)
    return PendingHit(**values)


@pytest.mark.parametrize("h,s,front,skip,why", [
    (hit(), snap(2), False, True, "cleared"),                            # toast gone
    (hit(), snap(0, toast(1, "x")), False, True, "went to 0"),           # all read
    (hit(), snap(1, toast(1, "x")), False, True, ""),                    # older chat read: not reacted (F10)
    (hit(badge_at_arrival=None), snap(0, toast(1, "x")), False, True, ""),
    (hit(), snap(None, toast(1, "x")), False, True, ""),
    (hit(teams_in_front_at_arrival=True), snap(2, toast(1, "x")), False, True, "front"),
    (hit(), snap(2, toast(1, "x")), True, True, "front"),
    (hit(teams_in_front_at_arrival=True), snap(2, toast(1, "x")), True, False, ""),
])
def test_reaction(h, s, front, skip, why):
    result = policy.reaction(h, s, front, skip)
    assert (why in result) if why else result == ""


def test_alert_and_whatsapp_texts():
    assert policy.alert_message("direct", "Anna - hi", True) == "Direct message: Anna - hi"
    assert policy.alert_message("direct", "Anna - hi", False) == "Direct message in Microsoft Teams."
    assert policy.alert_message("mention", "", True) == "@mention in Microsoft Teams."
    assert policy.whatsapp_message("mention", "Bob: secret", False, _at(12, 5)) == "Teams - @mention at 12:05"
    assert policy.whatsapp_message("direct", "Anna - hi", True, _at(9)) == "Teams - Direct message: Anna - hi"
    assert policy.whatsapp_message("direct", "", True, _at(9)) == "Teams - Direct message at 09:00"


@pytest.mark.parametrize("body,ok", [
    ("Message queued. You will receive it in a few seconds.", True), ("Message Sent", True),
    ("Message not sent: phone not activated", False), ("Error: APIKey is invalid. Message queued?", False),
    ("Your message was sent to the error queue", False), ("", False),
])
def test_whatsapp_accepted(body, ok):
    assert policy.whatsapp_accepted(body) is ok


def test_snapshot_ids():
    assert Snapshot(None, (toast(1, "a"), toast(5, "b"))).ids == {1, 5}


# ================================================================== unknown chat type (macOS / Linux)
@pytest.mark.parametrize("text,kind", [("Anna Example - hi", "chat"), ("Bob mentioned you in QA", "mention"),
                                       ("Daily - meeting starts in 5 min", "chat"), ("", "chat")])
def test_no_link_means_unknown_chat_type(text, kind):
    assert classify_link(None, text, MW) == kind


def test_empty_link_is_known_but_unhelpful():
    assert classify_link("", "Anna - hi", MW) == "other"


def test_link_may_be_a_bare_encoded_chat_id():
    assert classify_link("19%3Aaaa_bbb%40unq.gbl.spaces", "Anna - hi", MW) == "direct"
    assert classify_link("19:abc@thread.v2", "QA - Bob: hi", MW) == "group"


def test_chat_kind_wanted_by_default_and_can_be_switched_off():
    assert policy.is_wanted("chat", "Anna - hi", cfg()) is True
    assert policy.is_wanted("chat", "Anna - hi", cfg(alert_chat=False)) is False
    assert policy.alert_message("chat", "Anna - hi", True) == "Teams message: Anna - hi"
