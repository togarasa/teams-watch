# Roadmap

What is done, what is next, and what still needs real-world confirmation. New findings from research,
reviews or user reports are added here first. Features are built in the order of this list.

## Done

| # | Feature |
|---|---|
| 1 | Watcher for Windows: reads Teams notifications from the Windows notification database |
| 2 | Full-screen alert on every monitor; flashing, darker over time; a click closes it |
| 3 | Only direct messages and @mentions by default; group chats, meetings and calendar reminders stay quiet |
| 4 | Grace period: no alert if you already reacted (notification clicked, everything read, Teams in front) |
| 5 | Optional WhatsApp to your own phone (CallMeBot) if the alert is still open after N minutes, without message text by default |
| 6 | Settings window, quiet hours, ignore lists, own mention words, start at login, desktop launcher |
| 7 | Chat ids in URL-encoded Teams links are recognised |
| 8 | Clean architecture (domain / application / infrastructure / ui) with architecture tests |
| 9 | User guide with screenshots and videos, checked visually with playwright-cli |
| 10 | macOS: Notification Center database, frontmost app, CoreGraphics monitors, LaunchAgent, tkinter alert |
| 11 | Linux: D-Bus notifications via `dbus-monitor` (teams-for-linux, Teams web app), X11 active window, xrandr monitors, `.desktop` files |
| 12 | Unknown chat type (macOS/Linux) as its own kind: "Teams message" |
| 13 | Safety: a pid is trusted only if it is the right program and started before its pid file; `teams_watch.py --stop`; crashes go to `teams_watch_crash.log` |
| 14 | Four adversarial reviews; every finding reproduced before it was fixed, each with a regression test |
| 15 | CI on Windows, macOS and Ubuntu, with real-system integration tests (D-Bus, monitors, the alert process) |

## Needs confirmation on real systems

| # | What | How to help |
|---|---|---|
| C1 | Windows: classification checked against a real Teams notification | send the line from **Open log** for a message that was alerted wrongly or missed |
| C2 | CallMeBot: exact success / error texts | report what **Send test** answered |
| C3 | macOS: database path on macOS 15+ (reports mention an empty decoy file), whether Teams puts the chat id into the thread identifier (`thre`), Full Disk Access for a python started at login, keyboard focus of the alert, menu bar / Spaces, a display left of the main one | run it on a Mac and open an issue with what you saw |
| C4 | Linux: real `dbus-monitor` output of teams-for-linux (native / Flatpak) and the Teams web app, notification updates, BecomeMonitor on GNOME / KDE, alert stacking under Mutter / KWin / XWayland | run it on Linux with Teams and open an issue |

## Ideas

| # | Idea |
|---|---|
| I1 | Close the alert automatically when the message is read in Teams meanwhile |
| I2 | Trust a pid by its command line, not only by program name and start time |
| I3 | Wayland: a way to know whether Teams is in front |
