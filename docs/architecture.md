# Architecture

teams-watch follows a **clean (ports & adapters) architecture**: business rules in the centre,
I/O at the edge, and dependencies point inwards only. `tests/test_architecture.py` enforces the rules
on every test run.

```
             ┌──────────────────────────── teamswatch/bootstrap.py (composition root) ──────┐
             │ wires real adapters into the services; the only module that knows everything │
             └──────────────────────────────────────────────────────────────────────────────┘
   ui/settings_window.py ──►  application/  ◄── infrastructure/ (implements the ports)
         (tkinter)            watch_service.py        notification_db.py  (wpndatabase.db copy)
                              settings_controller.py  alert_screen.py     (blue_alert.ps1)
                              ports.py  ◄─────────────callmebot.py        (WhatsApp HTTP)
                                 │                    settings_store.py   (config.json)
                                 ▼                    event_log.py, windows.py, processes.py …
                              domain/
                              model.py  classification.py  settings.py  policy.py
                              (pure functions + dataclasses, no I/O)
```

## Layers and rules

| Layer | Contains | May import | Must not import |
|---|---|---|---|
| `domain` | `Toast`, `Snapshot`, `PendingHit`; classification of a toast; settings defaults, cleaning and validation; policies (quiet hours, "did the user react", alert and WhatsApp texts, "was the WhatsApp accepted") | stdlib without I/O (`re`, `html`, `urllib.parse`, `datetime`, `dataclasses`, `typing`) and `domain` | anything else, and no `open()` or `print()` |
| `application` | `ports.py` (Protocols for every outside dependency); `WatchService` (the poll loop); `SettingsController` (everything the settings window does) | `domain`, `application`, `typing`, `dataclasses`, `datetime` | `infrastructure`, `ui`, `bootstrap`, any I/O module (`os`, `sqlite3`, `subprocess`, `ctypes`, `json`, `urllib.request`, `tkinter`) |
| `infrastructure` | OS-neutral adapters (notification-DB copy, alert launcher + markers, watcher process, shortcut files, CallMeBot, JSON settings, event log, clock, logger) and one module per OS: `windows.py`, `macos.py`, `linux.py` (+ `posix.py` shared by macOS/Linux). `platforms.py` assembles the set for one OS | `domain`, `application.ports`, stdlib | `ui`, `bootstrap`, `application` services |
| `ui` | tkinter settings window (talks only to the `SettingsController` it is given) and the tkinter full-screen alert for macOS/Linux | `application` (controller, ports for types), `domain`, `tkinter`, `time` | `infrastructure`, `bootstrap`, I/O modules |
| `bootstrap` | file paths, builds and wires everything; `run_watcher()`, `run_gui()` | everything | — |
| entry scripts | `teams_watch.py` (watcher), `teams_watch_gui.pyw` (settings), `teams_alert.py` (macOS/Linux alert) | `teamswatch.bootstrap` only | — |

## Key decisions

- **Ports as `typing.Protocol`**: services depend on behaviour, not classes. Tests use small fakes
  instead of monkeypatching modules.
- **Pure domain**: the time ("now"), the Teams-in-front flag and the unread count are passed in,
  so every rule can be tested without Windows.
- **The watcher re-reads its settings every poll**: the settings window only writes `config.json`
  (atomically), and the watcher picks the changes up.
- **The alert is a separate PowerShell process**: it must survive the watcher, and it covers every
  monitor. It marks itself as open with `alerts\<time>_<pid>.alert`; a marker only counts if that
  pid is a running PowerShell.
- **Safety**: a pid is trusted only when the process image matches (python for the watcher,
  PowerShell for the alert). Stale files never get another program killed.

## Data flow of one poll (`WatchService.poll_once`)

1. Load the settings (cleaned: wrong types → default, numbers clamped).
2. A WhatsApp that is due goes out, if WhatsApp is still on and either the delay is 0 or the alert is still open.
3. Read a snapshot of the notification DB (unread badge + Teams toasts); on error, log it and try again next poll.
4. Forget seen ids that are gone (ids can be reused); classify new toasts and record them in the event log.
5. Wanted toasts wait `grace_seconds`; when due, they are dropped if the user reacted
   (toast gone, unread count 0, Teams in front).
6. Outside quiet hours: show one alert for the newest hit and schedule the WhatsApp.

## Platforms

| | Windows | macOS | Linux |
|---|---|---|---|
| Notifications | `wpndatabase.db` (copy, read, delete) | Notification Center DB (copy, read, delete; needs Full Disk Access) | `dbus-monitor` on `Notify` (background thread, last 10 min) |
| Chat type | from the toast's launch link | from the thread id if it is a Teams chat id, else **unknown** (`chat`) | always **unknown** (`chat`) |
| Unread count | toast badge | — | — |
| Teams in front | foreground window's process | `lsappinfo` bundle id | `xdotool` window title (X11; Wayland: never) |
| Alert | `blue_alert.ps1` (PowerShell) | `teams_alert.py` (tkinter, CoreGraphics monitors) | `teams_alert.py` (tkinter, `xrandr` monitors) |
| Process info / stop | Win32 API / `taskkill` | `ps` / SIGTERM | `ps` / SIGTERM |
| Autostart / desktop | `.lnk` in Startup / Desktop | LaunchAgent `.plist` / `.command` | `~/.config/autostart` / Desktop `.desktop` |
| Open file / URL | shell | `open` | `xdg-open` |

Rules (enforced in `tests/test_architecture.py`): OS-specific names live only in their platform module, and
only `bootstrap.py` and `platforms.py` decide by OS. Every platform can be built and tested from any OS,
because all OS calls are injected.
