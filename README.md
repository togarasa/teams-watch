# Teams watcher

```text
            _.-^-._
          .'       '.        _____                       __        __    _       _
         /           \      |_   _|__  __ _ _ __ ___  ___\ \      / /_ _| |_ ___| |__   ___ _ __
        |             |       | |/ _ \/ _` | '_ ` _ \/ __|\ \ /\ / / _` | __/ __| '_ \ / _ \ '__|
        |             |       | |  __/ (_| | | | | | \__ \ \ V  V / (_| | || (__| | | |  __/ |
       /               \      |_|\___|\__,_|_| |_| |_|___/  \_/\_/ \__,_|\__\___|_| |_|\___|_|
      /_________________\
             (   )             ~ never miss a direct message or an @mention again ~
              '-'
```

**Never miss a Microsoft Teams message again.** When someone writes to you directly or @mentions you,
Teams watcher covers your screens with a blue alert you can't overlook. It stays quiet for group chats,
meetings and calendar reminders. If you're away from your desk, it can also send a WhatsApp to your phone.

![The blue alert](docs/media/alert-screen.png)

| | Windows | macOS | Linux |
|---|---|---|---|
| Status | in daily use | experimental: not yet run on a real Mac | experimental: CI runs real D-Bus tests, not yet used with real Teams |
| Reads Teams notifications from | Windows notification database | Notification Center database (needs Full Disk Access) | D-Bus (`teams-for-linux` or the Teams web app in Chrome/Edge) |
| Tells 1:1 chats from group chats | yes | only if Teams provides the chat id | no: "Teams message" |
| Alert | PowerShell, all monitors | tkinter, all monitors | tkinter, all monitors (X11) |

> Not affiliated with or endorsed by Microsoft. "Microsoft Teams" is a trademark of Microsoft Corporation.
> The tool only *reads* the notifications your operating system already shows you; it never logs in to Teams.

## Features

- Alert for **direct messages** and **@mentions**. Group chats, meetings and the rest are optional, and Outlook/calendar reminders are never alerted.
- **Grace period** (default 30 s): no alert if you already reacted, for example by reading it in Teams, clicking the notification, or having Teams in front.
- **Full-screen alert on every monitor**, flashing and getting darker the longer it waits. A click anywhere closes it.
- Optional **WhatsApp** to your own phone via the free [CallMeBot](https://www.callmebot.com/blog/free-api-whatsapp-messages/) API, only if the alert is still open after N minutes. By default it contains no message text.
- **Quiet hours**, ignore lists and your own mention words. A **settings window** for everything.
- Start with the OS, and a desktop launcher.

## Install

Requires **Python 3.11+** with tkinter. Nothing else to install.

```bash
git clone https://github.com/togarasa/teams-watch.git
cd teams-watch
python3 teams_watch_gui.pyw --desktop-shortcut   # optional: desktop launcher
python3 teams_watch_gui.pyw --start              # settings window + start watching
python3 teams_watch.py --stop                    # stop the background watcher
```

On Windows type `python` instead of `python3`; the python.org installer includes tkinter.
On macOS use the python.org installer or Homebrew (`brew install python python-tk`).

**Windows:** Windows notifications for Microsoft Teams must be on.

**macOS:** give the Python that runs the watcher **Full Disk Access** (System Settings → Privacy & Security). Since macOS 15
the notification database is protected. Notifications for Microsoft Teams must be on.

**Linux:** use [teams-for-linux](https://github.com/IsmaelMartinez/teams-for-linux) or the Teams web app in Chrome/Edge,
with desktop notifications on. Needs `dbus-monitor` (package `dbus` / `dbus-bin`). Optional: `xdotool` ("Teams in front", X11 only) and `xrandr` (multi-monitor).
For Debian/Ubuntu: `sudo apt install python3 python3-tk python3-venv dbus-bin xdotool x11-xserver-utils`.

## Documentation

- [User guide](docs/user-guide.md), with screenshots and short videos
- [Architecture](docs/architecture.md): clean architecture, ports and adapters, and one adapter set per OS
- [Research notes](docs/research.md): how each OS stores notifications, with sources
- [Roadmap](ROADMAP.md)

## Development

```bash
python -m venv .venv
.venv/bin/pip install pytest coverage          # Windows: .venv\Scripts\pip
.venv/bin/python -m pytest tests -q            # unit + architecture tests
.venv/bin/python -m coverage run --branch --source=teamswatch -m pytest tests -q && .venv/bin/python -m coverage report
```

CI runs the tests on Windows, macOS and Ubuntu, plus real-system integration tests (D-Bus notifications,
monitors, and the alert process). See [AGENTS.md](AGENTS.md) for the rules this code base follows.

## Privacy

Everything stays on your computer, in the tool's folder (all git-ignored):
`config.json` holds your settings, including the WhatsApp key.
`teams_watch_payloads.log` holds every Teams notification seen, with sender and text. It is **on by default**,
so the filter can be checked and tuned; untick *Log every Teams notification* to switch it off.
`teams_watch_crash.log` holds error reports.
On Windows and macOS, a temporary copy of the system's notification database (with the notifications of
*all* apps) is made in your temp folder and deleted right after each check; a copy left behind by a crash
is removed at the next check.
Only the optional WhatsApp leaves the computer, through CallMeBot, and by default without the message text.

**Work computers:** check your employer's IT policy before using it. Reading the notification store may need
extra permissions (macOS Full Disk Access), and sending message text to a third party (WhatsApp/CallMeBot)
may not be allowed for work messages.

## License

[MIT](LICENSE) © 2026 Tolga Ulusoy
