# Documentation tools

These tools run on **Windows** (they capture the real Windows app and use PowerShell).

| File | What it does |
|---|---|
| `capture_screens.py` | Screenshots of the **real** settings window (with a demo settings folder, so no personal data) and of the real alert (shown 4 s). |
| `video_player.html` | Slide player for the explainer videos: screenshots + highlight boxes + captions. `?v=setup|alert|whatsapp&s=<seconds per slide>&manual=1` |
| `record_videos.js` / `record_videos.ps1` | Records the videos with **playwright-cli** (`page.screencast`, 1280×800) and remuxes them with Playwright's ffmpeg so they are seekable. |
| `build_guide.py` | `docs/user-guide.md` → `docs/user-guide.html`. |
| `check_guide.js` | Visual validation with playwright-cli: every image loads, every video has metadata, internal links resolve, no horizontal overflow. |

Order after a UI change: `capture_screens.py` → `record_videos.ps1` → `build_guide.py` →
`npx playwright-cli goto http://127.0.0.1:8765/user-guide.html` + `npx playwright-cli run-code --filename=check_guide.js`,
then look at screenshots of the page.

Note: Python's `http.server` answers range requests with `200`, so videos can't be scrubbed while served
from it. The files themselves are seekable (checked by loading them as a blob); opened as a local file,
the guide seeks normally.

The highlight boxes in `video_player.html` are pixel positions on `settings-window.png`
(captured at 100 % scaling, 822×1276). After the window layout changes, recapture and adjust `R` in the player.
