"""ports.SettingsStore: config.json next to the tool."""
import json
import os

from ..domain.settings import DEFAULTS, clean


class JsonSettingsStore:
    def __init__(self, path):
        self.path = path
        self._last_good = None

    def load(self):
        """Never raises. Missing file -> defaults; unreadable or half-written -> last good settings."""
        try:
            with open(self.path, encoding="utf-8-sig") as f:   # -sig: also files saved with a BOM
                cfg = clean(json.load(f))
        except FileNotFoundError:
            cfg = dict(DEFAULTS)
        except (OSError, ValueError, RecursionError):   # RecursionError: absurdly nested JSON
            return dict(self._last_good or DEFAULTS)
        self._last_good = cfg
        return dict(cfg)

    def save(self, cfg):
        """Atomic: write a temp file, then replace, so the watcher never reads half a file."""
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        os.replace(tmp, self.path)
