"""Value objects of the domain."""
from dataclasses import dataclass
from typing import Optional, Tuple

DIRECT, MENTION, GROUP, MEETING, OTHER = "direct", "mention", "group", "meeting", "other"
CHAT = "chat"   # a Teams message whose chat type the platform does not reveal (macOS, Linux)

LABEL = {DIRECT: "Direct message", MENTION: "@mention", GROUP: "Group message",
         MEETING: "Meeting", OTHER: "Teams", CHAT: "Teams message"}


@dataclass(frozen=True)
class Toast:
    """One Teams notification, as the operating system reports it."""
    id: int
    text: str                   # visible texts joined with " - "
    payload: str                # the raw notification (toast XML, plist summary, D-Bus call) for the log
    link: Optional[str] = None  # chat link / id if the platform gives one ("" = none); None = unknown


@dataclass(frozen=True)
class Snapshot:
    """What the notification store holds at one moment."""
    badge: Optional[int]           # Teams unread count, None if unknown
    toasts: Tuple[Toast, ...]

    @property
    def ids(self):
        return {t.id for t in self.toasts}


@dataclass(frozen=True)
class PendingHit:
    """A wanted toast waiting for its grace period to end."""
    toast_id: int
    kind: str
    text: str
    due: float                     # clock time when the grace period ends
    badge_at_arrival: Optional[int]
    teams_in_front_at_arrival: bool
