# Research notes

Facts the implementation relies on, with sources. Update when new evidence comes in
(for example a real toast payload from `teams_watch_payloads.log`).

## Windows notification database (`wpndatabase.db`)

- Location: `%LOCALAPPDATA%\Microsoft\Windows\Notifications\wpndatabase.db`, SQLite in WAL mode
  ([plaso parser](https://plaso.readthedocs.io/en/latest/_modules/plaso/parsers/sqlite_plugins/windows_push_notification.html)).
- Tables used: `Notification` (`Id`, `HandlerId`, `Type`, `Payload`, `ArrivalTime`, …) and
  `NotificationHandler` (`RecordId`, `PrimaryId` = app id). `Type` is `toast`, `badge`, `tile` …
  ([DEV Community](https://dev.to/hexfloor/cybersecurity-101-windows-notifications-5afn),
  [Jingle Bell write-up](https://woyag.gitbook.io/blog/hackthebox/sherlocks/dfir/2024-10-31-jingle-bell)).
- `Payload` is the toast XML; plaso decodes it as UTF-8 but it is not guaranteed to be valid UTF-8,
  so it is read as bytes and decoded with `errors="replace"`.
- The toast's `launch` attribute holds the app's deep link (e.g. `slack://…`), which identifies
  the conversation ([Jingle Bell write-up](https://woyag.gitbook.io/blog/hackthebox/sherlocks/dfir/2024-10-31-jingle-bell)).
- Verified on a Windows 11 PC (December 2026): new Teams registers as `MSTeams_8wekyb3d8bbwe!MSTeams`,
  writes a `badge` row (`<badge value="N"/>`) for the unread count; toasts are removed when dismissed.

## Microsoft Teams chat ids

- 1:1 chat: `19:<guid>_<guid>@unq.gbl.spaces`; group chat: `19:<id>@thread.v2`;
  meeting chat: `19:meeting_<id>@thread.v2`
  ([Graph chat get](https://learn.microsoft.com/en-us/graph/api/chat-get),
  [Graph chat list](https://learn.microsoft.com/graph/api/chat-list),
  [Microsoft Q&A](https://learn.microsoft.com/en-us/answers/questions/2116601/how-to-get-chat-id-from-teams-chat-ui)).
- Microsoft only shows `@unq.gbl.spaces` as the 1:1 example; that it is reserved for 1:1 is an inference.
- In deep links the chat id is **URL-encoded** (`19%3a…%40unq.gbl.spaces`)
  ([deep links](https://learn.microsoft.com/en-us/microsoftteams/platform/concepts/build-and-test/deep-link-teams),
  [chatMessage get](https://learn.microsoft.com/en-us/graph/api/chatmessage-get)).
  → the launch link must be HTML-unescaped and URL-decoded before matching (done).
- Open: the exact launch link of a new-Teams toast is not documented; confirm with a real payload.

## CallMeBot WhatsApp API

- `GET https://api.callmebot.com/whatsapp.php?phone=<+intl>&text=<urlencoded>&apikey=<key>`;
  free API for personal use only; key arrives on WhatsApp after the activation message; if it does
  not arrive within 2 minutes, retry after 24 h ([CallMeBot](https://www.callmebot.com/?p=5348),
  [move API key](https://www.callmebot.com/mov/)).
- The key is bound to the phone number it was issued for.
- The exact success/error texts are not documented; the code treats "Message queued/sent" without
  "not/error/invalid" as success. Confirm with a real response (roadmap C2).

## macOS

- Notification Center keeps delivered notifications in SQLite. Since macOS 15 Sequoia:
  `~/Library/Group Containers/group.com.apple.usernoted/db2/db`, protected by TCC. The reading
  process (Terminal / Python) needs **Full Disk Access**. Before Sequoia:
  `$(getconf DARWIN_USER_DIR)/com.apple.notificationcenter/db2/db`
  ([9to5Mac](https://9to5mac.com/2024/07/14/security-bite-apple-addresses-privacy-concerns-around-notification-center-database-in-macos-sequoia/),
  [Michael Tsai](https://mjtsai.com/blog/2024/07/15/sequoia-finally-addresses-notification-center-privacy)).
- Main table `record` (joined to `app` by `app_id`; `app.identifier` = bundle id) with the content in
  `data`, a binary plist (title, subtitle, body; not every key is always there)
  ([plaso parser](https://plaso-fork.readthedocs.io/en/latest/_modules/plaso/parsers/sqlite_plugins/mac_notificationcenter.html),
  [macfor KB](https://kb-macfor-io.pages.dev/docs/user-activity/notification-center)).
- New Teams on macOS: bundle id `com.microsoft.teams2` (classic: `com.microsoft.teams`).
- **Unverified:** one 2026 report says the db2 file can be a 0-byte decoy on current macOS. The exact plist
  keys (`req` → `titl`/`subt`/`body`/`thre`?) and whether Teams puts the chat id into the thread
  identifier must be confirmed on a real Mac (roadmap C3). Until then the chat type counts as *unknown*.

## Linux

- Microsoft retired its Teams Linux app. Users run **teams-for-linux** (unofficial Electron app, notifies
  through freedesktop D-Bus with app_name `teams-for-linux`) or the **Teams web app / PWA** in Chrome or Edge
  (app_name = the browser)
  ([teams-for-linux](https://github.com/IsmaelMartinez/teams-for-linux),
  [Microsoft Q&A](https://learn.microsoft.com/en-us/answers/questions/412397/teams-linux-app-freezes-after-receiving-a-chat-mes)).
- Notifications are `Notify(app_name, replaces_id, app_icon, summary, body, actions, hints, timeout)`
  method calls on `org.freedesktop.Notifications`. `dbus-monitor --session` with the rule
  `type='method_call',interface='org.freedesktop.Notifications',member='Notify'` shows them;
  dbus-monitor uses `BecomeMonitor` and falls back to eavesdropping. Some buses restrict monitoring
  ([GNOME Discourse](https://discourse.gnome.org/t/use-gdbus-to-eavesdrop-notifications-using-becomemonitor/22952),
  [dbus-monitor(1)](https://man.archlinux.org/man/dbus-monitor.1)).
- There is no chat id, so the chat type is *unknown*. Mentions are still found by their words.
- Active window: X11 via `xdotool getactivewindow getwindowname`. On Wayland there is no generic way,
  so "Teams in front" counts as false.
