# Teams watcher – user guide

**Never miss a Teams message again.** When someone writes to you directly or @mentions you,
Teams watcher covers your screens with a blue alert you can't miss. It stays quiet for group chats,
meetings and Outlook reminders. If you're away from your desk, it can also send a WhatsApp to your phone.

![The blue alert on screen](media/alert-screen.png)

---

## 1. Get started in one minute

<video src="media/setup.webm" controls width="800"></video>

*Video: setting it up (42 s)* – [open the video](media/setup.webm) if it does not play here

1. Double-click **Teams watcher** (the blue bell) on your desktop.
   ![Desktop icon](media/bell.png)
2. The settings window opens and the watcher starts. Bottom right, **Watcher running** shows in green.
3. That's it. The defaults are: alert for direct messages and @mentions, 30 seconds after the message arrives.

> **Important:** notifications must be **on** for Microsoft Teams in your operating system:
> Teams watcher reads those notifications. With *Do not disturb* / *Focus* on, the system may not keep them,
> and the watcher cannot see them.

**No desktop icon yet?** Run `python teams_watch_gui.pyw --desktop-shortcut` once in the tool's folder.
It creates a "Teams watcher" launcher on your desktop: a `.lnk` on Windows, a `.command` file on macOS,
and a `.desktop` file on Linux.

### macOS and Linux

Teams watcher also runs on macOS and Linux. Both are **experimental**: they are tested automatically, but
not yet with a real Teams account (see the roadmap). What is different:

| | macOS | Linux |
|---|---|---|
| Where Teams must run | the Microsoft Teams app | [teams-for-linux](https://github.com/IsmaelMartinez/teams-for-linux), or the Teams web app in Chrome/Edge with notifications allowed |
| One-time setup | System Settings → Privacy & Security → **Full Disk Access** → add the Python that runs Teams watcher (since macOS 15 the notification store is protected) | install `dbus-monitor` (package `dbus-bin` / `dbus`); optional: `xdotool` and `xrandr` |
| 1:1 chat vs group chat | told apart only if Teams provides the chat id; otherwise "Teams message" | always "Teams message": Linux does not say which chat it was |
| "Teams in front" counts as reacted | yes | X11 only (not on Wayland) |
| Unread count counts as reacted | no | no |

Because the chat type is often unknown on macOS and Linux, there is an extra choice under **Alert me for**:
*Teams messages whose chat type is unknown*. It is on by default. @mentions are still recognised by their words.

---

## 2. What happens when someone writes to you

<video src="media/alert.webm" controls width="800"></video>

*Video: from the message to the alert (25 s)* – [open the video](media/alert.webm) if it does not play here

| Step | What you see | What you can do |
|---|---|---|
| 1. Someone writes | Teams shows its normal pop-up | Nothing yet |
| 2. 30 seconds wait | Nothing | Read it in Teams, click the pop-up or bring Teams to the front: **no alert** |
| 3. No reaction | The **blue alert** on all monitors, with who wrote and what | Click anywhere, or press Enter or Esc, to close it |
| 4. Still not back after 2 min | A **WhatsApp** on your phone (if you set it up) | — |

The alert gets a bit darker every 3 minutes, so you can tell an old alert from a new one.

**When there is no alert:**
- Group chat messages without your name, Teams meeting reminders, reactions and calls
- Outlook calendar reminders: they come from Outlook, and the watcher never reads them
- During your **quiet hours**, if you switched them on
- When you already reacted within the 30 seconds

---

## 3. The settings window

![Settings window](media/settings-window.png)

| Section | What it does |
|---|---|
| **Alert me for** | Which messages raise the alert. Default: *Direct 1:1 chat messages* and *@mentions of me*, and on macOS/Linux *Teams messages whose chat type is unknown*. |
| **Filters** | *Mention words*: extra words that count as a mention, for example your first name. *Ignore senders / words*: never alert when the message contains them (comma separated). *Teams apps (Linux)*: which notifications count as Teams. Words without a dot are app names (`teams-for-linux`); words with a dot are web addresses in the text (`teams.microsoft.com`). |
| **Alert screen** | Colour, headline, how fast it gets darker, whether sender and text are shown, beep on or off. |
| **Timing** | *Check every*: how often it looks (default 5 s). *Quiet hours*: no alerts in this time, for example 18:00–08:00. *Wait before alert*: the 30-second grace period (0 = alert at once). *Count 'Teams window in front' as reacted*: no alert while you are working in Teams. *Start watcher when I log in*: starts it automatically when you log on (on macOS a LaunchAgent, on Linux `~/.config/autostart`). |
| **WhatsApp** | See [section 4](#4-whatsapp-to-your-phone-optional). |
| **Buttons** | **Save** applies at the watcher's next check (5 s by default). **Test alert** shows the blue screen now (unless one is already open). **Start/Stop watcher** switches it on or off. **Open log** shows every Teams notification it saw while *Log every Teams notification* is ticked. |
| **Latest Teams notifications seen** | The last 7 notifications and whether they raised an alert (`alert=True`). Handy to check why something did or did not alert. |

If you type something invalid (for example `25:00` as a time), **Save** tells you what is wrong and saves nothing.

---

## 4. WhatsApp to your phone (optional)

<video src="media/whatsapp.webm" controls width="800"></video>

*Video: setting up WhatsApp (32 s)* – [open the video](media/whatsapp.webm) if it does not play here

Teams watcher uses **CallMeBot**, a free service for sending WhatsApp messages to your *own* number (personal use only).

1. In the settings window, click **How to get the API key**.
2. Follow the page: save CallMeBot's number in your phone contacts and send it the activation text shown there.
3. Within about 2 minutes CallMeBot replies on WhatsApp with your **API key**.
   If nothing comes, the page says to try again after 24 hours.
4. Enter your **phone number** with country code (`+493023125000`) and the **API key**, then tick **Send me a WhatsApp**.
5. Press **Save**, then **Send test**. Your phone should get *"Teams watcher test - WhatsApp works."*

**When the WhatsApp comes:** *Wait (min)* = 2 means only if the blue alert is still open after 2 minutes, that is, when you're away.
Set it to 0 to always get it right away.

**Privacy:** by default the WhatsApp only says *"Teams - Direct message at 12:05"*: no name and no text.
Only if you tick *Include sender + message text* does that text go through CallMeBot.

---

## 5. Questions and problems

**I got a message and no alert.**
1. Is **Watcher running** green in the settings window? If not, press **Start watcher**.
2. Look at *Latest Teams notifications seen*. If the message isn't listed, Windows didn't keep the notification:
   check the Windows notification settings for Teams (see section 1).
3. If it's listed with `alert=False`, it wasn't counted as a direct message or mention. Add a word to *Mention words*,
   or send the line from **Open log** to whoever maintains the tool.
4. Did you react within the 30 seconds (Teams in front)? Then skipping the alert is intended.

**The alert comes too often.** Untick *Every group chat / channel message*, add senders to *Ignore senders*,
or switch on quiet hours.

**How do I stop it completely?** Press **Stop watcher** (or run `python3 teams_watch.py --stop`), and untick *Start watcher when I log in*.

**The watcher stopped by itself.** Look at `teams_watch_crash.log` in the tool's folder: every crash is written
there. Please report its content.

**macOS: "notification database not readable".** Give the Python that runs Teams watcher **Full Disk Access**
(System Settings → Privacy & Security), then start the watcher again.

**Linux: no alerts at all.** Check that `dbus-monitor` is installed, and that Teams notifications appear on
your desktop. Then look at *Latest Teams notifications seen*. If nothing is listed, the app name may be
different: add it under *Teams apps (Linux)*.

**"Send test" says the API key is invalid.** The key only works with the phone number it was issued for. Check the number, including `+` and the country code.

**What is stored on my PC?** `config.json` (your settings, including the WhatsApp key) and
`teams_watch_payloads.log` (the Teams notifications, up to about 1 MB plus one older file). Both stay in the
tool's folder and are never uploaded. The log is on by default so the filter can be checked; untick
*Log every Teams notification* if you don't want it. Errors go to `teams_watch_crash.log`.
To read the notifications on Windows and macOS, the watcher briefly copies the system's notification database
(which holds the notifications of *all* apps) into your temp folder (`teams_watch_wpn` / `teams_watch_nc`).
The copy is deleted right after each check; one left behind by a crash is removed at the next check.

**Work computer?** Check your employer's IT policy first, especially before sending message text to WhatsApp.
