"""Remembers recently opened rosters between runs."""

import json
import os
from pathlib import Path

from . import APP_NAME

MAX_RECENT = 6


def _default_path():
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / APP_NAME / "settings.json"


class Settings:
    def __init__(self, path=None):
        self.path = Path(path) if path else _default_path()
        try:
            recent = json.loads(self.path.read_text(encoding="utf-8"))["recent"]
            self._recent = [p for p in recent if isinstance(p, str)]
        except (OSError, ValueError, KeyError, TypeError):
            self._recent = []

    def recent(self):
        """Recently opened rosters that still exist."""
        return [p for p in self._recent if os.path.isfile(p)]

    def add_recent(self, path):
        self._recent = [path] + [p for p in self._recent if p != path]
        del self._recent[MAX_RECENT:]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"recent": self._recent}, indent=2), encoding="utf-8")
        except OSError:
            pass  # recents are a convenience, so never block opening a roster
