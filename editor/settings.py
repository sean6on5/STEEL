"""Remembers recently opened rosters, the career stats file and the game folders between runs."""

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
        folders = stored.get("folders")
        self._folders = {kind: path for kind, path in folders.items() if isinstance(path, str)} if isinstance(
            folders, dict) else {}
        tools = stored.get("tools")
        self._tools = {kind: path for kind, path in tools.items() if isinstance(path, str)} if isinstance(tools, dict) else {}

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

    def folders(self):
        """The folders with game files: {"mod": path, "original": path}. A drive can be away, so they may not exist."""
        return dict(self._folders)

    def set_folder(self, kind, path):
        self._folders = {**self._folders, kind: path} if path else {
            k: p for k, p in self._folders.items() if k != kind}
        self._write()

    def tool(self, kind):
        """A program or file the person chose, if it still exists."""
        path = self._tools.get(kind)
        return path if path and os.path.isfile(path) else None

    def set_tool(self, kind, path):
        self._tools = {**self._tools, kind: path}
        self._write()

    def _write(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(
                {"recent": self._recent, "career": self._career, "folders": self._folders,
                 "tools": self._tools}, indent=2), encoding="utf-8")
        except OSError:
            pass  # a convenience, so never block opening a roster
