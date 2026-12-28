"""Remembers recently opened rosters and the career stats file between runs."""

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
            stored = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            stored = {}
        stored = stored if isinstance(stored, dict) else {}
        recent, career = stored.get("recent"), stored.get("career")
        self._recent = [p for p in recent if isinstance(p, str)] if isinstance(recent, list) else []
        self._career = career if isinstance(career, str) else None

    def recent(self):
        """Recently opened rosters that still exist."""
        return [p for p in self._recent if os.path.isfile(p)]

    def add_recent(self, path):
        self._recent = [path] + [p for p in self._recent if p != path]
        del self._recent[MAX_RECENT:]
        self._write()

    def career(self):
        """The nhlng.db career stats are saved in, if it still exists."""
        return self._career if self._career and os.path.isfile(self._career) else None

    def set_career(self, path):
        self._career = path
        self._write()

    def _write(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"recent": self._recent, "career": self._career}, indent=2),
                                 encoding="utf-8")
        except OSError:
            pass  # a convenience, so never block opening a roster
