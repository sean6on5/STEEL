"""Remembers projects, recently opened rosters, the career stats file, the game folders
and what was changed on the Settings page between runs."""

import json
import os
from pathlib import Path

from . import APP_NAME

MAX_RECENT = 6


def _default_path():
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / APP_NAME / "settings.json"


PARTS = ("roster", "mod", "career")  # the files of a project


def _texts(value):
    """The entries of a stored {name: path} that make sense."""
    return {key: path for key, path in value.items() if isinstance(path, str)} if isinstance(value, dict) else {}


class Settings:
    def __init__(self, path=None):
        self.path = Path(path) if path else _default_path()
        self._recent, self._career, self._folders, self._tools, self._projects = [], None, {}, {}, []
        self._preferences = {}
        self._read()

    def _read(self):
        """Takes what is in the file. Done before each change too, as another window may have saved something."""
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        stored = stored if isinstance(stored, dict) else {}
        recent, career, projects = stored.get("recent"), stored.get("career"), stored.get("projects")
        self._recent = [p for p in recent if isinstance(p, str)] if isinstance(recent, list) else []
        self._career = career if isinstance(career, str) else None
        self._folders = _texts(stored.get("folders"))
        self._tools = _texts(stored.get("tools"))
        preferences = stored.get("preferences")
        self._preferences = preferences if isinstance(preferences, dict) else {}
        self._projects = [{part: "" for part in PARTS} | _texts(p) for p in projects
                          if {"id", "name", "roster"} <= _texts(p).keys()] if isinstance(projects, list) else []

    # ── Projects ───────────────────────────────────────────────────────────

    def projects(self):
        """The mods the person works on: {"id", "name", "roster", "mod", "career"}. The last two can be empty."""
        return [dict(p) for p in self._projects]

    def put_project(self, project):
        """Adds a project, or replaces the one with its ID. Returns whether that could be stored."""
        self._read()
        if any(p["id"] == project["id"] for p in self._projects):
            self._projects = [dict(project) if p["id"] == project["id"] else p for p in self._projects]
        else:
            self._projects = [*self._projects, dict(project)]
        return self._write()

    def remove_project(self, number):
        self._read()
        self._projects = [p for p in self._projects if p["id"] != number]
        self._preferences = {**self._preferences, "formulas": {
            key: formula for key, formula in self._formulas().items() if key != number}}
        return self._write()

    def _formulas(self):
        """The FHM import formulas of the projects that have their own, by project ID."""
        formulas = self._preferences.get("formulas")
        return formulas if isinstance(formulas, dict) else {}

    def has_formula(self, project):
        return project in self._formulas()

    def formula(self, project=None):
        """What was changed in a project's formula. Without one of its own, or without a project, that's the shared one."""
        return self._formulas()[project] if self.has_formula(project) else self._preferences.get("formula")

    def set_formula(self, value, project=None):
        """Returns whether it could be stored."""
        if not project:
            return self.set_preference("formula", value)
        self._read()
        self._preferences = {**self._preferences, "formulas": {**self._formulas(), project: value}}
        return self._write()

    # ── The rest ───────────────────────────────────────────────────────────

    def recent(self):
        """Recently opened rosters that still exist."""
        return [p for p in self._recent if os.path.isfile(p)]

    def add_recent(self, path):
        self._read()
        self._recent = [path] + [p for p in self._recent if p != path]
        del self._recent[MAX_RECENT:]
        self._write()

    def career(self):
        """The nhlng.db career stats are saved in, if it still exists."""
        return self._career if self._career and os.path.isfile(self._career) else None

    def set_career(self, path):
        self._read()
        self._career = path
        self._write()

    def folders(self):
        """The folders with game files: {"mod": path, "original": path}. A drive can be away, so they may not exist."""
        return dict(self._folders)

    def set_folder(self, kind, path):
        self._read()
        self._folders = {**self._folders, kind: path} if path else {
            k: p for k, p in self._folders.items() if k != kind}
        self._write()

    def tool(self, kind):
        """A program or file the person chose, if it still exists."""
        path = self._tools.get(kind)
        return path if path and os.path.isfile(path) else None

    def set_tool(self, kind, path):
        self._read()
        self._tools = {**self._tools, kind: path}
        self._write()

    def preference(self, name):
        """Something changed on the Settings page, as it was stored, or None."""
        return self._preferences.get(name)

    def set_preference(self, name, value):
        """Returns whether it could be stored."""
        self._read()
        self._preferences = {**self._preferences, name: value}
        return self._write()

    def _write(self):
        """Returns whether it worked. Mostly that's a convenience, so it never blocks opening a roster."""
        text = json.dumps({"recent": self._recent, "career": self._career, "folders": self._folders,
                           "tools": self._tools, "projects": self._projects,
                           "preferences": self._preferences}, indent=2)
        beside = self.path.with_name(self.path.name + ".new")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            beside.write_text(text, encoding="utf-8")
            os.replace(beside, self.path)  # so a crash can't leave half a file
        except OSError:
            return False
        return True
