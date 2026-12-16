"""Ports: everything the use cases need from the outside world. Infrastructure implements them."""
from typing import List, Optional, Protocol, Tuple


class NotificationSource(Protocol):
    def read(self): ...  # -> domain.model.Snapshot; may raise while the store is busy
    def close(self) -> None: ...  # stop helpers (e.g. dbus-monitor); called when the watcher exits


class AlertScreen(Protocol):
    def show(self, message: str, cfg: dict) -> None: ...
    def is_open(self) -> bool: ...


class Messenger(Protocol):
    def send(self, text: str, phone: str, apikey: str) -> Tuple[bool, str]: ...  # (accepted, info for the user)


class SettingsStore(Protocol):
    def load(self) -> dict: ...  # cleaned settings; never raises
    def save(self, cfg: dict) -> None: ...


class Foreground(Protocol):
    def teams_in_front(self) -> bool: ...


class EventLog(Protocol):
    def record(self, toast, kind: str, wanted: bool, enabled: bool) -> None: ...
    def recent(self, count: int) -> List[str]: ...
    def location(self) -> str: ...


class Clock(Protocol):
    def time(self) -> float: ...
    def sleep(self, seconds: float) -> None: ...
    def now(self): ...  # local datetime


class WatcherControl(Protocol):
    def running_pid(self) -> Optional[int]: ...
    def start(self) -> None: ...
    def stop(self, pid: int) -> bool: ...  # True when the process is gone


class Autostart(Protocol):
    def is_enabled(self) -> bool: ...
    def enable(self) -> None: ...
    def disable(self) -> None: ...


class Opener(Protocol):
    def open(self, target: str) -> None: ...
