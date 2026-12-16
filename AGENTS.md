# AGENTS.md

Guidance for AI coding agents working on **teams-watch**: a tool for Windows, macOS and Linux that watches
Microsoft Teams notifications and shows a full-screen alert (and optionally a WhatsApp) for direct messages
and @mentions. OS specifics live in `teamswatch/infrastructure/{windows,macos,linux,posix}.py`.

## Read first
1. `ROADMAP.md`: what is done and what comes next. Work in its order and mark finished items with the commit.
2. `docs/architecture.md`: the layers and their dependency rules. `tests/test_architecture.py` enforces them.
3. `docs/research.md`: external facts (notification DB, Teams chat ids, CallMeBot) and their sources.
4. `docs/user-guide.md`: what the user sees. Keep it in step with every user-visible change
   (rebuild screenshots, videos and HTML with `docs/tools/`, see `docs/tools/README.md`).

## Commands (from this folder; on Windows use `python` and `.venv\Scripts\`)
```bash
python3 -m venv .venv && .venv/bin/pip install pytest coverage markdown   # once (markdown: docs build)
.venv/bin/python -m pytest tests -q                                       # unit + architecture tests
.venv/bin/python -m coverage run --branch --source=teamswatch -m pytest tests -q && .venv/bin/python -m coverage report --fail-under=80
TEAMSWATCH_INTEGRATION=1 .venv/bin/python -m pytest tests/integration    # real-system tests (start processes)
python3 teams_watch_gui.pyw                                               # settings window
```
`run_tests.ps1` does the coverage run on Windows. CI: `.github/workflows/tests.yml` (Windows, macOS, Ubuntu).

## Rules
- **Layers:** domain has no I/O and imports nothing from the other layers. The application talks to
  the outside only through `application/ports.py`. Infrastructure implements the ports. `ui` gets its
  dependencies injected. Only `teamswatch/bootstrap.py` wires the real implementations.
- **Tests:** every change comes with tests, including edge cases; branch coverage stays ≥ 80 %.
  Tests never touch the real `config.json`, log, pid file, `alerts/`, the notification DB or the network.
  Use fakes for the ports, and temp dirs for infrastructure tests.
- **Privacy:** `config.json` (WhatsApp key), `teams_watch_payloads.log` (message texts), `teams_watch.pid`
  and `alerts/` are local and git-ignored. Never commit them, and never print the key.
- **Never send real WhatsApp messages or show long real alerts in tests.** A manual alert check uses `-AutoOkAfterMs`.
- **Commits:** conventional commits (`feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`), small and continuous.
- **Reviews:** after each iteration an adversarial reviewer reviews the change. Reproduce each finding
  before you fix it, add a regression test, and record the outcome in the roadmap or the commit.
- **Platforms:** OS-specific names only in their platform module; only `bootstrap.py` and `platforms.py`
  decide by OS (both enforced by tests). Inject every OS call so each platform is testable everywhere.
- **Process safety:** stop only processes you started. The Stop button and the watcher check the process
  image name before trusting a pid.
