"""Which kind of Teams notification is this? (direct, mention, group, meeting, other)

The chat type comes from the toast's launch link only, never from the message text, so a 1:1 message
that says "Kalender" or pastes a meeting link is still a direct message. Mentions come from the
visible text. Chat id formats: see docs/research.md.
"""
import html
import re
import urllib.parse

from .model import CHAT, DIRECT, GROUP, MEETING, MENTION, OTHER

DIRECT_RE = re.compile(r"@unq\.gbl\.spaces", re.I)                   # 19:<a>_<b>@unq.gbl.spaces
MEETING_RE = re.compile(r"meetup-join|19:meeting_|calendar|kalender", re.I)
GROUP_RE = re.compile(r"19:[^\"&\s/]*@thread\.(v2|skype|tacv2)", re.I)
LAUNCH_RE = re.compile(r"<toast\b[^>]*?\blaunch\s*=\s*(\"[^\"]*\"|'[^']*')", re.I | re.S)
TEXT_RE = re.compile(r"<text[^>]*>(.*?)</text>", re.S)


def words(csv):
    """'A, b ,,C' -> ['a', 'b', 'c']"""
    return [w.strip().lower() for w in (csv or "").split(",") if w.strip()]


def visible_text(payload):
    """All <text> elements of the toast, unescaped and joined with ' - '."""
    texts = (html.unescape(t).strip() for t in TEXT_RE.findall(payload))
    return " - ".join(t for t in texts if t)


def launch_of(payload):
    """The toast's launch link (where a click goes), XML-unescaped; '' if it has none.
    URL-decoding happens once, in classify()."""
    match = LAUNCH_RE.search(payload)
    if not match:
        return ""
    return html.unescape(match.group(1)[1:-1])


def classify(link, text, mention_words):
    """direct, mention, meeting, group, other - or chat when the platform gives no chat link (link None).
    `link` is the toast's launch link (Windows, via launch_of) or a chat/thread id."""
    if any(w in text.lower() for w in words(mention_words)):
        return MENTION
    if link is None:
        return CHAT
    launch = urllib.parse.unquote(link)
    if DIRECT_RE.search(launch) and "19:meeting_" not in launch.lower():
        return DIRECT
    if MEETING_RE.search(launch):
        return MEETING
    if GROUP_RE.search(launch):
        return GROUP
    return OTHER
