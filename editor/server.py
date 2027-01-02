"""Local web server behind the editor window. Only this computer can reach it."""

import base64
import hashlib
import html
import json
import os
import re
import secrets
import struct
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from urllib.parse import parse_qs, unquote, urlsplit

from . import APP_NAME, arena_data, arenas, cards, career_tool, containers, dxt, fhm_import, fields, gear, images, logos, masks, models, namemaps, pasted, preview, rings, teamart
from . import convert as formulas
from .career import PHASES, Career
from .dbfile import ChangedOnDisk, DbFile, SaveError
from .fhm import FOLDER as FHM_FOLDER
from .fhm import PREPARED, Library, fold, nhl_only
from .gamefiles import KINDS, SILHOUETTES, FolderError, GameFiles, game_root
from .music import Music, convert
from .player_form import EditError
from .roster import Roster, RosterError
from .settings import PARTS
from .teamcopy import ArenaCopier, Copier

WEB = Path(__file__).parent / "web"
STATIC = {
    "/arenas.js": ("arenas.js", "text/javascript; charset=utf-8"),
    "/textures.js": ("textures.js", "text/javascript; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/career_tool.js": ("career_tool.js", "text/javascript; charset=utf-8"),
    "/gear3d.js": ("gear3d.js", "text/javascript; charset=utf-8"),
    "/icon.ico": ("../../STEEL.ico", "image/x-icon"),
    "/logos.js": ("logos.js", "text/javascript; charset=utf-8"),
    "/loc.js": ("loc.js", "text/javascript; charset=utf-8"),
    "/music.js": ("music.js", "text/javascript; charset=utf-8"),
    "/namemaps.js": ("namemaps.js", "text/javascript; charset=utf-8"),
    "/teamcopy.js": ("teamcopy.js", "text/javascript; charset=utf-8"),
    "/team.js": ("team.js", "text/javascript; charset=utf-8"),
    "/lines.js": ("lines.js", "text/javascript; charset=utf-8"),
    "/ringart.js": ("ringart.js", "text/javascript; charset=utf-8"),
    "/strategy.js": ("strategy.js", "text/javascript; charset=utf-8"),
    "/settings.js": ("settings.js", "text/javascript; charset=utf-8"),
    "/rings.js": ("rings.js", "text/javascript; charset=utf-8"),
    "/player.js": ("player.js", "text/javascript; charset=utf-8"),
    "/projects.js": ("projects.js", "text/javascript; charset=utf-8"),
    "/transactions.js": ("transactions.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    **{f"/fonts/{font.name}": (f"fonts/{font.name}", "font/woff2") for font in (WEB / "fonts").glob("*.woff2")},
    **{f"/strategies/{rink.name}": (f"strategies/{rink.name}", "image/webp") for rink in (WEB / "strategies").glob("*.webp")},
}
LEVELS = (10, 12, 15, 17, 20)  # the FHM ratings the Settings page shows as examples
MAX_BODY = 1024 * 1024
MAX_PHOTO = 24 * 1024 * 1024  # LARGEST in cards.py squared, as base64
MAX_RINGS = 8 * 1024 * 1024  # seven rings as base64, and their logo
MAX_SONG = 256 * 1024 * 1024  # 20 minutes of sound
NUMBERS = r"[0-9]{1,6}(?:_[0-9]{1,6}){0,2}"


class PickerUnavailable(Exception):
    pass


class Unsaved(Exception):
    """Opening another file now would lose changes."""


def pick_file(mode, start_dir, name=""):
    """Path chosen in the system's Open, Save or folder dialog, or None if it was cancelled."""
    package_root = str(Path(__file__).parent.parent)
    result = subprocess.run(
        [sys.executable, "-m", "editor.pick_file", mode, start_dir, name],
        cwd=package_root, capture_output=True)
    if result.returncode:
        raise PickerUnavailable(
            "Couldn't show the file dialog. Drag a roster onto the launcher instead.")
    return result.stdout.decode("utf-8") or None


def _describe(path):
    return {"path": path, "name": os.path.basename(path), "folder": os.path.basename(os.path.dirname(path))}


def _same(path, other):
    return os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(other))


class Editor:
    """The open files and the settings, shared by all requests."""

    def __init__(self, settings, picker=pick_file, library=None):
        self.settings = settings
        self.picker = picker
        self.roster = None
        self.career = None
        self.project = None  # the ID of the open project. Without one, the settings' own mod folder is used
        self.dds_folder = ""  # where the last .dds was
        self.made_logos = None  # the art ID and the logos made for it, until they're saved
        self.library = library or Library(gear.HOME / FHM_FOLDER, gear.HOME / PREPARED)
        self.ring_designs = rings.Designs(settings.path.parent / "power rings")
        self.lock = threading.RLock()
        self.drawing = threading.Lock()
        self.game = None
        self.music = Music(settings.path.parent)
        self.converting = threading.Lock()
        self.read_game()

    # ── Files ──────────────────────────────────────────────────────────────

    def dirty(self):
        return [db for db in {id(db): db for db in (
            self.roster and self.roster.db, self.career and self.career.db, self.game.loc, self.music) if db}.values() if db.dirty]

    def open(self, path, discard=False, project=None):
        """Opens a roster, with the mod folder and career stats of its project. A roster that is in just one project
        opens that, so changes can't end up in the mod of another."""
        path = os.path.abspath(path)
        with self.lock:
            if self.dirty() and not discard:
                raise Unsaved("Save your changes first, or open the other roster without them.")
            roster = Roster(path)
            if project is None:
                having = [p["id"] for p in self.settings.projects() if _same(p["roster"], path)]
                project = self.project if self.project in having else having[0] if len(having) == 1 else None
            self.roster, self.project, self.made_logos = roster, project, None
            self.music.clear()
            self.read_game(fresh=True)
            self.career = Career(roster.db) if Career.has_stats(roster.db) else self._load_career(
                self.career_path())
            self.settings.add_recent(path)

    @staticmethod
    def _load_career(path):
        if not path:
            return None
        db = DbFile()
        try:
            db.load(path)
        except (OSError, ValueError, IndexError, struct.error):
            return None
        return Career(db) if Career.has_stats(db) else None

    def pick(self, discard=False):
        if self.dirty() and not discard:
            raise Unsaved("Save your changes first, or open the other roster without them.")
        recent = self.settings.recent()
        start = self.roster.db.path if self.roster else recent[0] if recent else ""
        path = self.picker("open", os.path.dirname(start) or str(Path.home()))
        if path:
            self.open(path, discard)
        return bool(path)

    def save(self, force=False):
        with self.lock:
            for db in self.dirty():
                db.save(force=force)

    def save_as(self):
        with self.lock:
            roster = self.open_roster()
        path = self.picker("save", os.path.dirname(roster.db.path), os.path.basename(roster.db.path))
        if path:
            with self.lock:
                roster.db.save(os.path.abspath(path), force=True)
                self.save()
                self.settings.add_recent(roster.db.path)
                self.change_project(roster=roster.db.path)
        return bool(path)

    def use_career_file(self, path=None):
        with self.lock:
            roster = self.open_roster()
        if path is None:
            path = self.picker("career", os.path.dirname(self.career_suggestion() or roster.db.path))
            if not path:
                return False
        with self.lock:
            if self.career and self.career.db.dirty:
                raise EditError("Save your changes first, then switch to another file.")
            career = self._load_career(os.path.abspath(path))
            if career is None:
                raise EditError(f"{os.path.basename(path)} has no career stats in it. "
                                "Choose the game's nhlng.db.")
            self.career = career
            if not self.change_project(career=career.db.path):
                self.settings.set_career(career.db.path)
        return True

    def career_suggestion(self):
        """An nhlng.db close to the roster."""
        if not self.roster:
            return None
        folder = Path(self.roster.db.path).parent
        for place in (folder, folder / "DB to NHLNG", folder.parent, folder.parent / "DB to NHLNG"):
            if (place / "nhlng.db").is_file():
                return str(place / "nhlng.db")
        return None

    # ── Projects ───────────────────────────────────────────────────────────

    def project_of(self, number):
        for project in self.settings.projects():
            if project["id"] == number:
                return project
        raise EditError("This project isn't there any more.")

    def current_project(self):
        """The open project, or None."""
        return next((p for p in self.settings.projects() if p["id"] == self.project), None)

    def change_project(self, **parts):
        """Remembers other files for the open project. Returns whether one is open."""
        project = self.current_project()
        if project:
            self.settings.put_project({**project, **parts})
        return bool(project)

    def career_path(self):
        project = self.current_project()
        return project["career"] if project else self.settings.career()

    def folder_paths(self):
        """The mod folder is the open project's own. All projects share the original game."""
        project, paths = self.current_project(), self.settings.folders()
        return {**paths, "mod": project["mod"]} if project else paths

    def open_project(self, number, discard=False):
        project = self.project_of(number)
        if not os.path.isfile(project["roster"]):
            raise EditError(f"The roster of {project['name']} isn't at {project['roster']}. "
                            "Edit the project to choose where it is now.")
        self.open(project["roster"], discard, number)

    def save_project(self, wanted):
        """Adds a project, or changes the one with the ID in `wanted`. Files that didn't change aren't checked, as a
        drive can be away."""
        values = {key: str(wanted.get(key) or "").strip().strip('"') for key in ("name", *PARTS)}
        with self.lock:
            old = self.project_of(wanted["id"]) if wanted.get("id") else None
            if not values["name"]:
                raise EditError("Give the project a name.")
            if any(p["name"].casefold() == values["name"].casefold() and p["id"] != (old and old["id"])
                   for p in self.settings.projects()):
                raise EditError(f"There is a project named {values['name']} already.")
            if not values["roster"]:
                raise EditError("Choose the project's roster.")
            for part in PARTS:
                if values[part]:
                    values[part] = os.path.abspath(values[part])
            changed = [part for part in PARTS if not old or values[part] != old[part]]
            if "roster" in changed and not os.path.isfile(values["roster"]):
                raise EditError(f"There is no roster at {values['roster']}.")
            if "mod" in changed and values["mod"]:
                game_root(values["mod"])
            if "career" in changed and values["career"] and not self._load_career(values["career"]):
                raise EditError(f"{os.path.basename(values['career'])} has no career stats in it. "
                                "Choose the game's nhlng.db.")
            is_open = bool(old) and old["id"] == self.project
            if is_open and changed and self.dirty():
                raise EditError("Save your changes first, then choose other files for this project.")
            project = {"id": old["id"] if old else secrets.token_hex(4), **values}
            if not self.settings.put_project(project):
                raise EditError(f"Couldn't write {self.settings.path}, so the project isn't saved.")
            # A new project of just what is open now takes it over, with changes that aren't saved yet.
            if not old and not self.project and self.roster and _same(project["roster"], self.roster.db.path):
                now = self.folder_paths().get("mod") or "", self.career.db.path if self.career else ""
                own = bool(self.career) and self.career.db is self.roster.db
                if project["mod"] == now[0] and (own or project["career"] == now[1]):
                    self.project = project["id"]
        return {"saved": project["id"], "reopen": self.project != project["id"] or is_open and bool(changed)}

    def remove_project(self, number):
        """Forgets a project. Its files stay, and stay open if they are."""
        with self.lock:
            project = self.project_of(number)
            if number == self.project:
                self.settings.set_folder("mod", project["mod"])
                if project["career"]:
                    self.settings.set_career(project["career"])
                self.project = None
            self.settings.remove_project(number)

    def choose_part(self, part, now=""):
        """Asks for one of a project's files. None if that was cancelled."""
        mode, title = {"roster": ("open", "Choose the project's roster"),
                       "mod": ("folder", f"Choose the folder with the files of {KINDS['mod']}"),
                       "career": ("career", "")}[part]
        near = now or (self.settings.recent() or [""])[0]
        folder = now if part == "mod" and now else os.path.dirname(near)
        return self.picker(mode, folder or str(Path.home()), title)

    def projects(self):
        found = []
        for project in self.settings.projects():
            away = [what for part, what, there in (("roster", "roster", os.path.isfile), ("mod", "mod folder", os.path.isdir),
                                                   ("career", "career stats file", os.path.isfile))
                    if project[part] and not there(project[part])]
            found.append({**project, "file": os.path.basename(project["roster"]), "away": away})
        return found

    # ── Game files ─────────────────────────────────────────────────────────

    def read_game(self, fresh=False):
        """Looks at the game folders again, as a modder can add files at any time. Changes to the language file that
        aren't saved are kept, unless it's `fresh`."""
        folders = self.folder_paths()
        loc = self.game.loc if self.game and not fresh else None
        self.game = GameFiles(folders.get("mod"), folders.get("original"), loc if loc and loc.dirty else None)
        self.league_names = self.game.leagues()
        self.music.game = self.game

    def set_folder(self, kind, path=None):
        """Remembers a game folder. No path asks for one, and an empty one forgets it."""
        if kind not in KINDS:
            raise LookupError
        if self.game.loc and self.game.loc.dirty or self.music.dirty:
            raise EditError("Save your changes first, then choose another folder.")
        if path is None:
            now = self.folder_paths()
            path = self.picker("folder", now.get(kind) or next(filter(None, now.values()), str(Path.home())),
                               f"Choose the folder with the files of {KINDS[kind]}")
            if not path:
                return False
        path = path.strip().strip('"')
        if path:
            path = os.path.abspath(path)
            game_root(path)
        with self.lock:
            if kind != "mod" or not self.change_project(mod=path):
                self.settings.set_folder(kind, path)
            self.read_game()
        return True

    def folders(self):
        """What the start screen says about both folders."""
        paths = self.folder_paths()
        return [{"kind": kind, "path": paths.get(kind, ""), "problem": self.game.problems.get(kind),
                 "found": self.game.summary(kind) if self.game.roots.get(kind) else None} for kind in KINDS]

    def picture(self, kind, number, extra=None):
        """(a function that draws it, stamp) from the game's own files, or else from the folders beside the editor. None if neither has it."""
        game, key = self.game, int(number) if extra is None else (int(number), int(extra))
        def beside():
            return gear.picture(kind, number) if extra is None else None
        if (kind == "mask") == (extra is not None) and (stamp := game.look(kind, key)):
            return (lambda: game.picture(kind, key) or beside()), stamp
        png = beside()
        return ((lambda: png), hashlib.sha1(png).hexdigest()) if png else None

    def jersey_picture(self, *numbers):
        numbers = tuple(map(int, numbers))
        stamp = self.game.look("jersey", numbers)
        return ((lambda: self.game.picture("jersey", numbers)), stamp) if stamp else None

    # ── Teams ──────────────────────────────────────────────────────────────

    def team(self, team):
        """Everything on a team's Team Data, Jerseys, Equipment and Strategy tabs, with the names the game's menus have."""
        teams = self.open_roster().team_data
        page = teams.page(team)
        art = page["values"].get("artAbbr")
        page["loc"] = {
            "texts": self.game.team_texts(art), "ready": bool(self.game.loc),
            "sharing": [t["id"] for t in teams.sharing_art(art) if t["id"] != team] if art else []}
        page["jerseyNames"] = self.game.jersey_names(
            {f"{j['cut']}_{j['art']}_{j['variant']}" for j in page["jerseys"]})
        return page

    def all_jerseys(self):
        """What is known about every jersey, to choose one from."""
        about = self.open_roster().team_data.jersey_owners()
        return {**about, "names": self.game.jersey_names({*about["called"], *self.game.available()["jersey"]})}

    def texts(self):
        """Every text in the language file: [key, text, the original's text if that's another]."""
        loc, original = self.game.editable_loc(), self.game.original_loc()
        stock = {key.lower(): text for key, text in original.all()} if original else {}
        found = []
        for key, text in loc.all():
            was = stock.get(key.lower())
            found.append([key, text] if was in (None, text) else [key, text, was])
        return {"path": loc.path, "texts": found, "hasOriginal": bool(original)}

    def edit_texts(self, changes):
        loc = self.game.editable_loc()
        loc.edit(changes)
        self.league_names = self.game.leagues()
        found = loc.find(changes)
        return {"texts": [[loc.spelled(key), found[key]] for key in changes],
                "leagues": self.roster.named_leagues(self.league_names) if self.roster else []}

    def edit_team(self, team, what, body):
        roster = self.open_roster()
        teams, more = roster.team_data, {}
        match what:
            case []:
                teams.edit(team, body["changes"])
            case ["strategy"]:
                teams.strategies.edit(team, body["changes"])
            case ["loc"]:
                self.edit_texts(body["changes"])
            case ["look"]:
                more = {"copied": self.copy_look(team, body["from"], bool(body.get("keep")), body["items"])}
            case ["jersey"]:
                teams.add_jersey(team, body["cut"], body["art"], body["variant"])
            case ["jersey", row]:
                teams.edit_jersey(team, int(row), body["changes"])
            case ["jersey", row, "remove"]:
                teams.remove_jersey(team, int(row))
            case ["jersey", row, "move"]:
                teams.move_jersey(team, int(row), body["step"])
            case ["gear", kind]:
                teams.add_gear(team, kind, body.get("jersey"))
            case ["gear", kind, "remove"]:
                teams.remove_gear(team, kind, body["rows"])
            case ["gear", kind, row]:
                teams.color_gear(team, kind, int(row), body["colors"])
            case _:
                raise LookupError
        return {**self.team(team), "team": next(t for t in roster.teams if t["id"] == team),
                "leagues": roster.named_leagues(self.league_names), **more}

    def texture(self, kind, number):
        return (self.game.texture(kind, int(number)) if number.isdecimal() else None) or gear.texture(kind, number)

    def import_mask(self, style, paint):
        """Asks for a .dds and puts it in the mod as a mask paint."""
        written = self.import_dds(f"Choose the DDS for mask style {style}, paint {paint}",
                                  lambda data: (*self.game.write_mask(style, paint, data), dxt.note(data, "DXT1")))
        if not written:
            return {"done": False}
        path, replaced, note = written
        return {"done": True, "file": os.path.basename(path), "replaced": replaced, "note": note}

    def make_card(self, pid, photo):
        """Makes a player's card from a photo and puts it in the mod. A player without a card gets one."""
        try:
            made = {name: cards.make(name, photo) for name in cards.FRAMES}
            with self.lock:
                roster = self.open_roster()
                values = roster.player(pid)["values"]
                if "card" not in values:
                    raise EditError("Players in this roster have no cards.")
                self.read_game()  # the mod may have changed since
                numbers = {p["id"]: roster.card_of(p["id"]) for p in roster.players}
                number, changes = values["card"], {}
                if not 0 < number < SILHOUETTES:
                    number = changes["card"] = self.game.free_card(numbers.values())
                try:
                    files = self.game.write_card(number, made)
                finally:
                    self.read_game()
                if values.get("hasCard") is False:
                    changes["hasCard"] = True
                return {**roster.edit(pid, changes), "unsaved": self.state()["unsaved"], "card": {
                    "number": number, "given": "card" in changes, "replaced": all(replaced for _, replaced in files),
                    "shared": [roster.full_name(other) for other, card in numbers.items() if card == number and other != pid]}}
        except images.ImageError as ex:
            raise EditError(str(ex)) from ex

    def import_dds(self, title, write):
        """Asks for a .dds and gives its bytes to `write`, which puts it in the mod. Returns what that returns, or None
        if no file was chosen."""
        path = self.picker("open-dds", self.dds_folder, title)
        if not path:
            return None
        self.dds_folder = os.path.dirname(path)
        try:
            with open(path, "rb") as f:
                data = f.read(masks.LARGEST_FILE)
        except OSError as ex:
            raise EditError(f"Couldn't read {os.path.basename(path)}: {ex.strerror or ex}.") from ex
        with self.lock:
            self.read_game()  # the mod may have changed since
            try:
                return write(data)
            except images.ImageError as ex:
                raise EditError(str(ex)) from ex
            finally:
                self.read_game()

    def export_dds(self, data, name):
        """Saves a .dds where the person wants it."""
        path = self.picker("save-dds", self.dds_folder, name)
        if not path:
            return {"done": False}
        self.dds_folder = os.path.dirname(path)
        masks.write(os.path.abspath(path), data)
        return {"done": True, "file": os.path.basename(path)}

    def import_art(self, key, numbers):
        """Asks for a .dds and puts it in the mod as a team logo or a part of a uniform."""
        slot = teamart.find(key, numbers)

        def write(data):
            made = teamart.put(self.game, key, numbers, data)
            return *made, dxt.note(data, teamart.kind(self.game, key, numbers))
        written = self.import_dds(f"Choose the DDS for: {slot.title}", write)
        if not written:
            return {"done": False}
        path, replaced, made_from, note = written
        return {"done": True, "file": os.path.basename(path), "replaced": replaced, "madeFrom": made_from, "note": note}

    def export_art(self, key, numbers):
        self.read_game()
        try:
            data, name = teamart.export(self.game, key, numbers)
        except images.ImageError as ex:
            raise EditError(str(ex)) from ex
        return self.export_dds(data, name)

    def copy_art(self, key, source, numbers):
        """Copies a whole file of a logo or uniform from another one."""
        with self.lock:
            self.read_game()  # the mod may have changed since
            try:
                path, replaced = teamart.copy(self.game, key, source, numbers)
            except images.ImageError as ex:
                raise EditError(str(ex)) from ex
            finally:
                self.read_game()
        return {"done": True, "file": os.path.basename(path), "replaced": replaced}

    # ── Every logo made from one ───────────────────────────────────────────

    def choose_logo(self, art, background):
        """Asks for a team's main logo and makes the others from it. Nothing is written before save_logos."""
        background = logos.color(background)
        path = self.picker("open-logo", self.dds_folder, "Choose the main logo, a PNG or DDS with transparency")
        if not path:
            return {"done": False}
        self.dds_folder = os.path.dirname(path)
        try:
            with open(path, "rb") as f:
                main = logos.read(f.read(masks.LARGEST_FILE))
        except OSError as ex:
            raise EditError(f"Couldn't read {os.path.basename(path)}: {ex.strerror or ex}.") from ex
        except images.ImageError as ex:
            raise EditError(str(ex)) from ex
        made = logos.make_all(main, background)
        with self.lock:
            self.read_game()
            self.made_logos = art, made
            slots = teamart.about(self.game, teamart.LOGO, [art])
        return {"done": True, "name": os.path.basename(path), "logos": [
            {"key": slot["key"], "title": slot["title"], "file": slot["file"], "from": slot["from"]} for slot in slots]}

    def _made_logos(self, art):
        if not self.made_logos or self.made_logos[0] != art:
            raise EditError("Choose the logo again.")
        return self.made_logos[1]

    def change_small_logo(self, art, background, placed):
        """Makes the small logo again, on another color or in another size or place."""
        background, placed = logos.color(background), logos.view(*placed)
        with self.lock:
            made = self._made_logos(art)
            made[logos.SMALL] = logos.make(logos.SMALL, made[logos.MAIN], background, placed)
        return {"done": True}

    def save_logos(self, art, keys):
        """Puts the made logos in the mod."""
        files, problems = [], []
        with self.lock:
            made = self._made_logos(art)
            if not keys or not set(keys) <= made.keys():
                raise ValueError
            self.read_game()  # the mod may have changed since
            try:
                for key in dict.fromkeys(keys):
                    try:
                        path, replaced, _ = teamart.put(self.game, key, [art], masks.to_dds(made[key]))
                        files.append({"file": os.path.basename(path), "replaced": replaced})
                    except (images.ImageError, FolderError, SaveError) as ex:
                        problems.append(f"{teamart.ALL[key].title}: {ex}")
            finally:
                self.read_game()
        return {"made": files, "problems": problems}

    def made_logo(self, key):
        made = self.made_logos and self.made_logos[1].get(key)
        return images.png(images.rows(made)) if made else None

    # ── Songs ──────────────────────────────────────────────────────────────

    def songs(self):
        with self.lock:
            self.read_game()
            return {**self.music.page(), "unsaved": self.state()["unsaved"]}

    def put_song(self, slots, data, title, artist):
        """Puts a song in the given places: a .wav that gets converted, or an .sps that is already."""
        mod = self.game.roots.get("mod")
        if data[:4] == b"RIFF":
            with self.converting:  # it takes a while, and the rest of the editor keeps working
                data = convert(data)
        with self.lock:
            if self.game.roots.get("mod") != mod:
                raise EditError("Another mod was opened in the meantime, so the song wasn't put in.")
            self.music.put(slots, data, title, artist)
            return self.songs()

    def change_songs(self, what, slots):
        with self.lock:
            (self.music.restore if what == "restore" else self.music.undo)(slots)
            return self.songs()

    def song_sound(self, number, original):
        with self.lock:
            song = self.music.song(number, original)
        return self.music.player.wav(song)

    # ── Menu pictures made from textures ───────────────────────────────────

    def preview_tools(self):
        """Where Blender and the scene are: what the person chose, or else what is found."""
        return {"blender": self.settings.tool("blender") or preview.find_blender(),
                "scene": self.settings.tool("scene") or preview.find_scene()}

    def choose_preview_tool(self, kind):
        titles = {"blender": "Choose blender.exe", "scene": "Choose the Blender scene, NHL_Legacy_Jersey Preview Generator.blend"}
        if kind not in titles:
            raise LookupError
        path = self.picker(f"open-{kind}", os.path.dirname(self.preview_tools()[kind] or ""), titles[kind])
        if path:
            self.settings.set_tool(kind, os.path.abspath(path))
        return self.preview_tools()

    def previews(self, team):
        """A team's jerseys, with the game that each one's texture is from, or None."""
        with self.lock:
            self.read_game()
            jerseys = [(j["cut"], j["art"], j["variant"]) for j in self.open_roster().team_data.page(team)["jerseys"]]
            path = teamart.find("uniformjersey", (0, 0, 0)).path
            found = {numbers: self.game.texture_file(path.format(*numbers)) for numbers in jerseys}
        return {"jerseys": {"_".join(map(str, numbers)): file and file[0] for numbers, file in found.items()},
                **self.preview_tools()}

    def make_previews(self, jerseys):
        """Draws the menu pictures of jerseys, given as (cut, art, variant), and puts them in the mod."""
        tools = self.preview_tools()
        if not tools["blender"]:
            raise EditError("Blender wasn't found on this computer. Install it from blender.org, or choose its blender.exe.")
        if not tools["scene"]:
            raise EditError("Choose the Blender scene from the Jersey Preview Creator first.")
        with self.lock:
            self.read_game()
            game = self.game
        if not game.roots.get("mod"):
            raise FolderError(game.problems.get("mod") or "Choose the folder with your mod files first, under Game files.")
        with self.drawing:  # it takes a while, and the rest of the editor keeps working
            try:
                made, problems = preview.draw(game, jerseys, **tools)
            except preview.PreviewError as ex:
                raise EditError(str(ex)) from ex
        files = []
        with self.lock:
            self.read_game()  # the mod may have changed since
            try:
                for numbers, dds in made.items():
                    try:
                        path, replaced, _ = teamart.put(self.game, preview.MENU, numbers, dds)
                        files.append({"file": os.path.basename(path), "replaced": replaced})
                    except (images.ImageError, FolderError, SaveError) as ex:
                        problems[numbers] = str(ex)
            finally:
                self.read_game()
        return {"made": files, "problems": {"_".join(map(str, numbers)): text for numbers, text in problems.items()}}

    def team_look(self, team, source, keep):
        """What there is to copy from another team."""
        with self.lock:
            self.read_game()  # files may have been added since
            return {"groups": Copier(self.open_roster(), self.game, source, team, keep).plan()}

    def copy_look(self, team, source, keep, items):
        self.read_game()
        try:
            return Copier(self.open_roster(), self.game, source, team, keep).copy(items)
        finally:
            self.read_game()

    def arena_look(self, arena, source):
        """What there is to copy from another arena."""
        with self.lock:
            self.read_game()
            return {"groups": ArenaCopier(self.open_roster(), self.game, source, arena).plan()}

    def copy_arena_look(self, arena, source, items):
        self.read_game()
        try:
            copied = ArenaCopier(self.open_roster(), self.game, source, arena).copy(items)
        finally:
            self.read_game()
        return {**self.edit_arena(arena, {}), "copied": copied}

    def crowds(self):
        """Which crowd textures there are, and the art ID of each team, to choose whose to copy."""
        with self.lock:
            self.read_game()  # files may have been added since
            teams = self.open_roster()._records(fields.TEAMS)
            return {"teams": {r.get_int("vfEq"): r.get_int("lOnr") for r in teams}, "have": teamart.crowds(self.game)}

    def art_picture(self, key, numbers, widest=256):
        game = self.game
        stamp = teamart.stamp(game, key, numbers)
        return ((lambda: teamart.png(game, key, numbers, widest)), f"{stamp}|{widest}") if stamp else None

    def name_map(self, numbers):
        with self.lock:
            self.read_game()  # files may have been added since
            try:
                return namemaps.read(self.game, numbers)
            except images.ImageError as ex:
                raise EditError(str(ex)) from ex

    def write_name_map(self, numbers, stamp, areas):
        with self.lock:
            self.read_game()
            try:
                path, replaced, _ = namemaps.write(self.game, numbers, stamp, areas)
            except images.ImageError as ex:
                raise EditError(str(ex)) from ex
            finally:
                self.read_game()
        return {"file": os.path.basename(path), "replaced": replaced}

    def export_mask(self, style, paint):
        """Saves a mask paint as a .dds, where the person wants it."""
        self.read_game()
        found = self.game.layers("mask", paint, style)
        if not found or found[0].kind not in images.BLOCKS:
            raise EditError(f"Your game files have no texture for mask style {style}, paint {paint}.")
        return self.export_dds(masks.to_dds(found[0]), f"goaliehelmet_{style}_{paint}_cm.dds")

    # ── Arenas ─────────────────────────────────────────────────────────────

    def arena(self, arena):
        """Everything on an arena's Arena Data tab."""
        values = self.open_roster().arena_data.data(arena)
        return {"values": values, "files": arena_data.files(self.game, values), "ready": bool(self.game)}

    def edit_arena(self, arena, changes):
        roster = self.open_roster()
        roster.arena_data.edit(arena, changes)
        return {**self.arena(arena), "arena": next(a for a in roster.arenas if a["id"] == arena)}

    def arena_textures(self, arena):
        with self.lock:
            self.read_game()  # files may have been added since
            return arenas.page(self.open_roster(), self.game, arena)

    def arena_picture(self, kind, number, index):
        """(a function that draws it, stamp), or None."""
        game = self.game
        stamp = arenas.look(game, kind, number) if kind in arenas.FILES else None
        return ((lambda: arenas.png(game, kind, number, index)), stamp) if stamp else None

    def import_arena(self, kind, number, index):
        """Asks for a .dds and puts it in the mod as an arena texture. No index makes a new file."""
        written = self.import_dds(f"Choose the DDS for: {arenas.FILES[kind][1]} {number}",
                                  lambda data: arenas.put(self.game, kind, number, index, data))
        if not written:
            return {"done": False}
        path, replaced, about = written
        return {"done": True, "file": os.path.basename(path), "replaced": replaced, "note": about}

    def export_arena(self, kind, number, index):
        """Saves an arena texture as a .dds, where the person wants it."""
        self.read_game()
        name, texture = arenas.export(self.game, kind, number, index)
        return self.export_dds(masks.to_dds(texture), name)

    # ── Any other texture ──────────────────────────────────────────────────

    def texture_files(self):
        """Every file that can have textures in it, in the mod and the original game."""
        with self.lock:
            self.read_game()  # files may have been added since
            game = self.game
        return {"folders": containers.index(game), "has": [kind for kind in KINDS if game.roots.get(kind)]}

    def texture_file(self, path, only=None):
        with self.lock:
            self.read_game()
            return containers.page(self.game, path, only)

    def file_picture(self, path, item, only=None, large=False, solid=False):
        """(a function that draws it, stamp), or None."""
        game = self.game
        stamp = containers.stamp(game, path, only)
        return ((lambda: containers.png(game, path, item, only, 1024 if large else 256, solid)),
                f"{stamp}|{item}|{large}|{solid}") if stamp else None

    def import_file(self, path, item):
        """Asks for a .dds and puts it in the mod in place of any texture."""
        written = self.import_dds(f"Choose the DDS for a texture in {path.rpartition('/')[2]}",
                                  lambda data: containers.put(self.game, path, item, data))
        if not written:
            return {"done": False}
        target, replaced, about = written
        return {"done": True, "file": os.path.basename(target), "replaced": replaced, "note": about}

    def export_file(self, path, item, only=None):
        self.read_game()
        return self.export_dds(*containers.export(self.game, path, item, only))

    # ── Power rings ────────────────────────────────────────────────────────

    def arena_ring(self, arena):
        with self.lock:
            self.read_game()
            return rings.page(self.open_roster(), self.game, arena, self.ring_designs.read)

    def ring_picture(self, number, event):
        """(a function that draws it, stamp), or None."""
        game = self.game
        stamp = rings.look(game, number, event)
        return ((lambda: rings.png(game, number, event)), stamp) if stamp else None

    def save_rings(self, number, made, design):
        """Writes the rings the window has drawn. `made` is {event: DXT1 bytes as base64}."""
        pictures = {int(event): rings.texture(base64.b64decode(pixels, validate=True)) for event, pixels in made.items()}
        with self.lock:
            self.read_game()
            try:
                files = rings.save(self.game, number, pictures)
                self.ring_designs.write(number, design)
            finally:
                self.read_game()
        return {"files": files}

    def import_ring(self, number, event):
        """Asks for a .dds with all frames and puts it in the mod, with the light that goes with it."""
        files = self.import_dds(f"Choose the DDS for: {rings.EVENTS[event]} ring {number}",
                                lambda data: rings.save(self.game, number, {event: rings.from_dds(data)}))
        return {"done": bool(files), "file": files and files[0]}

    def export_ring(self, number, event):
        self.read_game()
        name, texture = rings.export(self.game, number, event)
        return self.export_dds(masks.to_dds(texture), name)

    def open_roster(self):
        if not self.roster:
            raise EditError("No roster is open.")
        return self.roster

    def state(self):
        return {
            "folders": self.folders(),
            "file": _describe(self.roster.db.path) if self.roster else None,
            "recent": [_describe(p) for p in self.settings.recent()],
            "projects": self.projects(),
            "project": self.project,
            "career": self.career_path() or "",
            "unsaved": [os.path.basename(db.path) for db in self.dirty()],
        }

    # ── Career stats ───────────────────────────────────────────────────────

    def career_of(self, pid):
        roster = self.open_roster()
        goalie, name = roster.is_goalie(pid), roster.full_name(pid)
        if not self.career:
            suggestion = self.career_suggestion()
            return {"file": None, "suggestion": suggestion and _describe(suggestion)}
        own = self.career.db is roster.db
        there = self.career.name_of(pid)
        return {
            "file": _describe(self.career.db.path),
            "own": own,
            # The same ID can be someone else if the two files don't belong together.
            "otherName": None if own or there == "" or (there or "").casefold() == name.casefold() else there or "",
            "columns": self.career.columns(goalie),
            "rows": self.career.rows(pid, goalie),
        }

    def copy_player(self, source, targets, keys):
        """Copies some of a player to others. Besides what Roster.copy takes, `keys` can have "career"."""
        roster, kept = self.open_roster(), []
        keys = list(dict.fromkeys(keys))
        targets = [pid for pid in dict.fromkeys(targets) if pid != source]
        if "contract" in keys and any(map(roster.is_free, [source, *targets])):
            keys.remove("contract")
            kept.append("The contract wasn't copied, as free agents don't have one.")
        career = "career" in keys
        if career:
            keys.remove("career")
            if not self.career:
                raise EditError("Choose the nhlng.db to keep career stats in first. The Career Data tab asks for it.")
            for pid in (source, *targets):
                roster.find(pid)
            if len({roster.is_goalie(pid) for pid in (source, *targets)}) > 1:
                raise EditError("Skaters and goalies can't be copied to each other.")
            if not any(self.career.rows(source, roster.is_goalie(source)).values()):
                career = False
                kept.append("There were no career stats to copy.")
        if keys or not (career or kept):
            roster.copy(source, targets, keys)
        if career:
            self.career.copy(source, targets, roster.is_goalie(source))
        about = [roster.player(pid) for pid in targets]
        return {"copied": len(targets), "kept": kept,
                "players": [{"player": a["player"], "jerseys": a["jerseys"]} for a in about]}

    def set_career(self, pid, changes):
        roster = self.open_roster()
        roster.find(pid)
        if not self.career:
            raise EditError("Choose the nhlng.db to keep career stats in first.")
        self.career.set_rows(pid, roster.is_goalie(pid), changes)
        return self.career_of(pid)

    def suggest(self, pid, query):
        roster = self.open_roster()
        bio = roster.player(pid)["values"]
        return self.library.nhl_people(
            self.library.suggest(bio["first"], bio["last"], bio["born"], roster.is_goalie(pid), query))

    def fhm_stats(self, pid, number):
        """An NHL career from the exports, trimmed to what this file can hold."""
        goalie = self.open_roster().is_goalie(pid)
        stats = self.library.stats(number)
        if stats is None or not self.career:
            raise EditError("Those stats aren't ready yet.")
        answer = {"notes": []}
        for phase in PHASES:
            answer[phase], notes = self.career.fit(nhl_only(stats)[phase], goalie, phase)
            answer["notes"] += [f"{'Playoffs ' if phase == 'playoffs' else ''}{note}" for note in notes]
        return answer

    def pasted_stats(self, pid, table, leagues=None, names=None):
        """The seasons in a table copied from a web page, trimmed to what this file can hold. Stores nothing."""
        roster = self.open_roster()
        goalie = roster.is_goalie(pid)
        if not self.career:
            raise EditError("Choose the nhlng.db to keep career stats in first.")
        answer = {**pasted.career(table, goalie, roster.teams, leagues, names), "notes": []}
        for phase in PHASES:
            answer[phase], notes = self.career.fit(answer[phase], goalie, phase)
            answer["notes"] += [f"{'Playoffs ' if phase == 'playoffs' else ''}{note}" for note in notes]
        return answer

    def fhm_people(self, pid, query):
        """Skaters and goalies, whether or not they have a career. Without a search, those like `pid`."""
        roster = self.open_roster()
        first, last, born, goalie = "", "", "", False
        if pid is not None:
            bio, goalie = roster.player(pid)["values"], roster.is_goalie(pid)
            first, last, born = bio["first"], bio["last"], bio["born"]
        return self.library.nhl_people(self.library.suggest(first, last, born, goalie, query, everyone=True), everyone=True)

    def _fhm_person(self, number):
        person = self.library.person(number)
        if person is None:
            raise EditError("The FHM data isn't ready yet.")
        return person

    def fhm_person(self, number, year=None):
        """Someone from the exports as the game would have them, with the ratings of one season."""
        roster, person = self.open_roster(), self._fhm_person(number)
        limits = roster.field_limits(person["goalie"])
        formula, start = self.formula(), self.import_choices()
        rated = fhm_import.seasons(person, formula)
        if year not in person["ratings"]:
            year = fhm_import.first_season(rated, start["season"])
        return {
            "goalie": person["goalie"],
            "bio": fhm_import.bio(person, limits, roster.draft_teams()),
            "sameAge": fhm_import.bio(person, limits, roster.draft_teams(), year).get("born"),
            "seasons": rated,
            "year": year,
            "attributes": fhm_import.attributes(person, year, limits, formula) if year else {},
            "fixed": {code: rule["fixed"] for code, rule in formula["goalie" if person["goalie"] else "skater"].items()
                      if "fixed" in rule},
            "start": start,
            "games": {phase: sum(row["gp"] for row in nhl_only(person["stats"])[phase]) for phase in PHASES},
            "careerFile": bool(self.career),
        }

    def import_person(self, number, year, parts, pid=None, same_age=False):
        """Imports someone over the player `pid`, or as a new player. Returns the ID.
        With `same_age`, the birth year is moved so their age in the game fits that season."""
        roster, person = self.open_roster(), self._fhm_person(number)
        goalie = person["goalie"]
        parts = set(parts) & set(fhm_import.PARTS)
        if pid is None:
            parts.add("bio")
        elif roster.is_goalie(pid) != goalie:
            raise EditError("A goalie can only be imported over a goalie, and a skater over a skater.")
        if not parts:
            raise EditError("Choose what to import.")
        if "career" in parts and not self.career:
            raise EditError("Choose the nhlng.db to keep career stats in first. The Career Data tab asks for it.")
        limits, values = roster.field_limits(goalie), {}
        if "bio" in parts:
            values.update(fhm_import.bio(person, limits, roster.draft_teams(),
                                         year if same_age and year in person["ratings"] else None))
            if pid is None or fold(roster.full_name(pid)) != fold(f"{person['first']} {person['last']}"):
                values.update(fhm_import.looks(person, limits))
        if "attributes" in parts:
            if year not in person["ratings"]:
                raise EditError("FHM has no ratings for that season.")
            values.update(fhm_import.attributes(person, year, limits, self.formula()))
        if pid is None:
            if goalie:
                values = {**{key: v for key, v in fhm_import.NEW_GOALIE.items() if key in limits}, **values}
            pid = roster.add(goalie, values)
        elif values:
            if values.get("potential") and "accuracy" in limits and not roster.player(pid)["values"].get("accuracy"):
                values["accuracy"] = 1  # the game sets both or neither
            roster.edit(pid, values)
        stats = nhl_only(person["stats"])
        if "career" in parts and any(stats.values()):
            self.career.set_rows(pid, goalie, {
                phase: self.career.fit(stats[phase], goalie, phase)[0] for phase in PHASES})
        return pid

    # ── Settings page ──────────────────────────────────────────────────────

    def formula(self):
        """How FHM ratings become the game's, with what the person changed for the open project."""
        return formulas.read(self.settings.formula(self.project), strict=False)

    def import_choices(self):
        return fhm_import.choices(self.settings.preference("import"))

    def preferences(self):
        formula, project = self.formula(), self.current_project()
        return {
            "project": project and {"name": project["name"], "own": self.settings.has_formula(project["id"])},
            # Whose formula can be copied. Projects without their own have the shared one.
            "copies": [*([{"id": "", "name": "Shared formula"}] if project else []),
                       *({"id": p["id"], "name": p["name"]} for p in self.settings.projects()
                         if p["id"] != self.project and self.settings.has_formula(p["id"]))],
            "formula": formula, "original": formulas.default_formula(),
            "levels": LEVELS, "examples": formulas.examples(formula, LEVELS),
            "skills": {role: list(names.items()) for role, names in formulas.SKILL_NAMES.items()},
            "ratings": {"skater": fields.SKATER_RATINGS, "goalie": fields.GOALIE_RATINGS},
            "import": self.import_choices(),
        }

    def set_preferences(self, changes):
        """Takes a whole formula, the project to copy one from ("" for the shared one), or the import's starting
        choices. The formula is the open project's own. The choices are for all projects."""
        with self.lock:
            stored = []
            if "copy" in changes:
                number = changes["copy"] and self.project_of(changes["copy"])["id"]
                copied = formulas.read(self.settings.formula(number), strict=False)
                stored.append(self.settings.set_formula(formulas.changes(copied), self.project))
            if "formula" in changes:
                try:
                    formula = formulas.read(changes["formula"])
                except ValueError as ex:
                    raise EditError(str(ex)) from ex
                stored.append(self.settings.set_formula(formulas.changes(formula), self.project))
            if "import" in changes:
                stored.append(self.settings.set_preference("import", fhm_import.choices(changes["import"])))
            if not all(stored):
                raise EditError(f"Couldn't write {self.settings.path}, so the change isn't kept.")
        return self.preferences()

    def try_people(self, query):
        """People with a career in the FHM data, to try the formula on."""
        if not fold(query):
            return []
        return self.library.suggest("", "", "", False, query, limit=40, everyone=True)

    def try_formula(self, number, year=None):
        """Someone's ratings with the formula as it is now and as it came, and those in the open roster."""
        person, formula = self._fhm_person(number), self.formula()
        rated = fhm_import.seasons(person, formula)
        if not rated:
            raise EditError("FHM has no ratings for this player.")
        if year not in person["ratings"]:
            year = fhm_import.first_season(rated)
        place = formulas.position(person["ratings"][year])

        def ratings(how):
            values = formulas.convert(person["ratings"][year], fhm_import.penalties(person, year), how)
            return {"overall": formulas.overall(values, place),
                    "ratings": {key[7:]: value for key, value in values.items() if key.startswith("rating:")}}
        return {"id": number, "name": f"{person['first']} {person['last']}".strip(), "goalie": place == 4,
                "year": year, "seasons": rated, "now": ratings(formula), "original": ratings(None),
                "roster": self._ratings_here(person, place == 4)}

    def _ratings_here(self, person, goalie):
        """The ratings the same person has in the open roster, if it's clear who that is."""
        if not self.roster:
            return None
        name = fold(f"{person['first']} {person['last']}")
        same = [p for p in self.roster.players
                if (p["pos"] == "G") == goalie and fold(f"{p['first']} {p['last']}") == name]
        if len(same) > 1:
            same = [p for p in same if p["born"] == person["born"]]
        if len(same) != 1:
            return None
        values = self.roster.player(same[0]["id"])["values"]
        return {"overall": same[0]["overall"],
                "ratings": {key[7:]: value for key, value in values.items() if key.startswith("rating:")}}

    # ── Career Stat Update Tool ────────────────────────────────────────────

    def career_file(self):
        """The open nhlng.db, or one to suggest."""
        self.open_roster()
        suggestion = None if self.career else self.career_suggestion()
        return {"file": self.career and _describe(self.career.db.path), "suggestion": suggestion and _describe(suggestion)}

    def _ready_for_careers(self):
        roster = self.open_roster()
        if not self.career or self.library.status()["state"] != "ready":
            raise EditError("Open the Career Stat Update Tool again.")
        return roster, self.career, self.library

    def career_matches(self):
        with self.lock:
            return career_tool.overview(*self._ready_for_careers())

    def clear_careers(self, players):
        if not self.career:
            raise EditError("Choose the nhlng.db to keep career stats in first.")
        career_tool.clear(self.open_roster(), self.career, players)
        return {"cleared": len(players)}

    def update_careers(self, picks):
        files = self._ready_for_careers()
        notes = career_tool.update(*files, picks)
        return {"updated": len(picks), "notes": notes, "stored": career_tool.room(self.career)}


def make_server(editor, port=0):
    """A server on 127.0.0.1. Port 0 picks a free one."""
    token = secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status, body, content_type, cache="no-store", headers=()):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            for name, value in headers:
                self.send_header(name, value)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; media-src blob:; style-src 'self' 'unsafe-inline'; "
                             "frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, value, status=200):
            self._send(status, json.dumps(value, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

        def _error(self, status, message):
            self._json({"error": message}, status)

        def _allowed(self):
            """Other web pages can send requests here too, so check both the address
            they used and, for data, the token that only our own page is given."""
            port = self.server.server_address[1]
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                self._error(403, "Wrong address.")
                return False
            if self.path.startswith("/api/") and not secrets.compare_digest(
                    self.headers.get("X-Editor-Token", "").encode(), token.encode()):
                self._error(403, "Reload the page to reconnect.")
                return False
            return True

        def do_GET(self):
            if not self._allowed():
                return
            url = urlsplit(self.path)
            path = url.path
            if path == "/":
                page = (WEB / "index.html").read_text(encoding="utf-8")
                page = page.replace("{{TOKEN}}", token).replace("{{APP}}", html.escape(APP_NAME))
                self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            elif path in STATIC:
                name, content_type = STATIC[path]
                self._send(200, (WEB / name).read_bytes(), content_type)
            elif path.startswith("/ringfont/"):
                found = rings.font(unquote(path.removeprefix("/ringfont/")))
                self._send(200, *found) if found else self._error(404, "No such font.")
            elif path == "/picture/file":
                about = {key: values[0] for key, values in parse_qs(url.query).items()}
                try:
                    found = editor.file_picture(about["path"], about["item"], self._game(about.get("from")), "large" in about, "solid" in about)
                except LookupError:
                    found = None
                self._drawn(found)
            elif path.startswith("/picture/"):
                self._picture(path.split("/")[2:])
            elif path.startswith("/api/texture/"):
                self._texture(path.split("/")[3:])
            elif path.startswith("/api/model/"):
                self._model(path.removeprefix("/api/model/"))
            elif m := re.fullmatch(r"/api/song/([0-9]{1,4})(/original)?", path):
                self._answer(lambda: editor.song_sound(int(m[1]), bool(m[2])))
            elif path.startswith("/api/layers/"):
                self._layers(path.removeprefix("/api/layers/"))
            elif path.startswith("/api/"):
                query = {key: values[0] for key, values in parse_qs(url.query).items()}
                self._answer(lambda: self._get(unquote(path).split("/")[2:], query))
            else:
                self._error(404, "Not found.")

        def _picture(self, parts):
            if len(parts) == 2 and parts[0] == "made":
                png = editor.made_logo(parts[1])
                return self._send(200, png, "image/png") if png else self._error(404, "No picture.")
            ring = re.fullmatch(r"ring/([0-9]{1,4})/([0-6])", "/".join(parts))
            arena = re.fullmatch(r"arena/([a-z]+)/([0-9]{1,9})/([0-9]{1,9})", "/".join(parts))
            m = re.fullmatch(r"([a-z]+)/([0-9]{1,9})(?:_([0-9]{1,9}))?(?:_([0-9]{1,9}))?", "/".join(parts))
            if ring:
                found = editor.ring_picture(int(ring[1]), int(ring[2]))
            elif arena:
                found = editor.arena_picture(arena[1], int(arena[2]), int(arena[3]))
            elif m and m[1].removeprefix("large") in teamart.ALL:
                try:
                    found = editor.art_picture(m[1].removeprefix("large"), [int(n) for n in m.groups()[1:] if n],
                                               1024 if m[1].startswith("large") else 256)
                except LookupError:
                    found = None
            elif m and m[4]:
                found = editor.jersey_picture(*m.groups()[1:]) if m[1] == "jersey" else None
            else:
                found = editor.picture(*m.groups()[:3]) if m else None
            self._drawn(found)

        @staticmethod
        def _game(kind):
            """One of the two games, or None for whichever has the file."""
            return kind if kind in KINDS else None

        def _drawn(self, found):
            """Sends a picture, given as (a function that draws it, stamp) or None."""
            if not found:
                return self._error(404, "No picture.")
            draw, stamp = found
            # The browser asks every time, so a picture changes as soon as its file does.
            tag = f'"{hashlib.sha1(stamp.encode()).hexdigest()}"'
            if self.headers.get("If-None-Match") == tag:
                return self._send(304, b"", "image/png", cache="no-cache", headers=[("ETag", tag)])
            if png := draw():
                self._send(200, png, "image/png", cache="no-cache", headers=[("ETag", tag)])
            else:
                self._error(404, "No picture.")

        def _texture(self, parts):
            found = editor.texture(*parts) if len(parts) == 2 else None
            if found:
                self._send(200, found.pixels, "application/octet-stream",
                           headers=[("X-Texture", f"{found.kind} {found.width} {found.height}")])
            else:
                self._error(404, "No preview for this one.")

        def _model(self, name):
            m = re.fullmatch(r"([a-z]+)((?:_[0-9]{1,5}){0,2})", name)
            which = [int(n) for n in m[2].split("_")[1:]] if m else []
            found = models.packed(m[1], *which) if m and len(which) < 2 else None
            if m and not found and (part := editor.game.model(m[1], *which)):
                found = models.pack(part)
            if found:
                self._send(200, found[1], "application/octet-stream", headers=[("X-Corners", str(found[0]))])
            else:
                self._error(404, "There is no 3D model for this.")

        def _layers(self, name):
            """Every size of every layer, one after the other. The header says what they are."""
            m = re.fullmatch(r"([a-z]+)(?:_([0-9]{1,5}))?/([0-9]{1,9})", name)
            uniform = re.fullmatch(r"([a-z]+)/([0-9]{1,9})_([0-9]{1,9})_([0-9]{1,9})", name)
            if uniform and uniform[1] in teamart.SLOTS[teamart.UNIFORM]:
                found = teamart.layers(editor.game, uniform[1], [int(n) for n in uniform.groups()[1:]])
            else:
                found = editor.game.layers(m[1], int(m[3]), int(m[2] or 0)) if m else None
            if found and all(texture.kind in images.BLOCKS or uniform for texture in found):
                about = [[t.kind, t.width, t.height, 1 + len(t.copies)] for t in found]
                self._send(200, b"".join(t.pixels for whole in found for t in (whole, *whole.copies)),
                           "application/octet-stream", headers=[("X-Layers", json.dumps(about))])
            else:
                self._error(404, "Your game files don't have the textures for this.")

        def _get(self, parts, query):
            match parts:
                case ["state"]:
                    editor.read_game()
                    return editor.state()
                case ["index"]:
                    return editor.open_roster().index(editor.league_names)
                case ["schema"]:
                    return editor.open_roster().schema(editor.game, editor.league_names)
                case ["player", number]:
                    return editor.open_roster().player(int(number))
                case ["transactions"]:
                    return editor.open_roster().transactions.state()
                case ["team", team]:
                    return editor.team(int(team))
                case ["team", team, "look", source]:
                    return editor.team_look(int(team), int(source), query.get("keep") == "1")
                case ["loc"]:
                    with editor.lock:
                        return editor.texts()
                case ["arena", arena]:
                    return editor.arena_textures(int(arena))
                case ["arena", arena, "ring"]:
                    return editor.arena_ring(int(arena))
                case ["arena", arena, "look", source]:
                    return editor.arena_look(int(arena), int(source))
                case ["arena", arena, "data"]:
                    return editor.arena(int(arena))
                case ["art", what, numbers] if re.fullmatch(NUMBERS, numbers):
                    return {"slots": teamart.about(editor.game, what, [int(n) for n in numbers.split("_")])}
                case ["name-map", numbers] if re.fullmatch(NUMBERS, numbers):
                    return editor.name_map([int(n) for n in numbers.split("_")])
                case ["texture-files"]:
                    return editor.texture_files()
                case ["texture-file"]:
                    return editor.texture_file(query["path"], self._game(query.get("from")))
                case ["crowds"]:
                    return editor.crowds()
                case ["previews", team]:
                    return editor.previews(int(team))
                case ["jerseys"]:
                    return editor.all_jerseys()
                case ["team-gear", team]:
                    return editor.open_roster().team_gear(int(team))
                case ["lines", team]:
                    return editor.open_roster().lines(int(team))
                case ["career", number]:
                    return editor.career_of(int(number))
                case ["songs"]:
                    return editor.songs()
                case ["career-tool"]:
                    return editor.career_matches()
                case ["career-tool", "file"]:
                    return editor.career_file()
                case ["settings"]:
                    return editor.preferences()
                case ["settings", "people"]:
                    return editor.try_people(query.get("q", ""))
                case ["settings", "try", person]:
                    year = query.get("year")
                    return editor.try_formula(int(person), int(year) if year else None)
                case ["fhm"]:
                    editor.library.start()
                    return editor.library.status()
                case ["fhm", "suggest", number]:
                    return editor.suggest(int(number), query.get("q", ""))
                case ["fhm", "people"]:
                    over = query.get("over")
                    return editor.fhm_people(int(over) if over else None, query.get("q", ""))
                case ["fhm", "person", person]:
                    year = query.get("year")
                    return editor.fhm_person(int(person), int(year) if year else None)
                case ["fhm", "stats", person, number]:
                    return editor.fhm_stats(int(number), int(person))
            raise LookupError

        def _post(self, parts, body):
            match parts:
                case ["pick"]:
                    return {"opened": editor.pick(bool(body.get("discard"))), **editor.state()}
                case ["open"]:
                    editor.open(body["path"], bool(body.get("discard")))
                    return {"opened": True, **editor.state()}
                case ["project"]:
                    return {**editor.save_project(body), **editor.state()}
                case ["project", "choose", part] if part in PARTS:
                    return {"path": editor.choose_part(part, body.get("now") or "")}
                case ["project", number, "open"]:
                    editor.open_project(number, bool(body.get("discard")))
                    return {"opened": True, **editor.state()}
                case ["project", number, "remove"]:
                    editor.remove_project(number)
                    return editor.state()
                case ["folder", kind]:
                    return {"chosen": editor.set_folder(kind, body.get("path")), **editor.state()}
                case ["save"]:
                    editor.save(bool(body.get("force")))
                    return editor.state()
                case ["settings"]:
                    return editor.set_preferences(body)
                case ["save-as"]:
                    return {"saved": editor.save_as(), **editor.state()}
                case ["mask", ("import" | "export") as way, style, paint] if style.isdecimal() and paint.isdecimal():
                    return (editor.import_mask if way == "import" else editor.export_mask)(int(style), int(paint))
                case ["card", number]:
                    photo = cards.photo(body["width"], body["height"], base64.b64decode(body["pixels"], validate=True))
                    return editor.make_card(int(number), photo)
                case ["arena", ("import" | "export") as way, kind, number, index] if kind in arenas.FILES:
                    if way == "export":
                        return editor.export_arena(kind, int(number), int(index))
                    return editor.import_arena(kind, int(number), None if index == "new" else int(index))
                case ["texture-file", "import"]:
                    return editor.import_file(body["path"], body["item"])
                case ["texture-file", "export"]:
                    return editor.export_file(body["path"], body["item"], self._game(body.get("from")))
                case ["ring", ("import" | "export") as way, number, event] if re.fullmatch(r"[0-9]{1,4}", number) and re.fullmatch("[0-6]", event):
                    return (editor.import_ring if way == "import" else editor.export_ring)(int(number), int(event))
                case ["ring", number] if re.fullmatch(r"[0-9]{1,4}", number):
                    return editor.save_rings(int(number), body["rings"], body["design"])
                case ["art", ("import" | "export") as way, key, numbers] if re.fullmatch(NUMBERS, numbers):
                    work = editor.import_art if way == "import" else editor.export_art
                    return work(key, [int(n) for n in numbers.split("_")])
                case ["logos", art, *what] if re.fullmatch(r"[0-9]{1,6}", art):
                    match what:
                        case ["choose"]:
                            return editor.choose_logo(int(art), body["color"])
                        case ["small"]:
                            return editor.change_small_logo(int(art), body["color"], [body.get("zoom", 100), body.get("across", 0), body.get("down", 0)])
                        case ["save"]:
                            return editor.save_logos(int(art), body["keys"])
                    raise LookupError
                case ["art", "copy", key, numbers] if re.fullmatch(NUMBERS, numbers) and re.fullmatch(NUMBERS, body["from"]):
                    return editor.copy_art(key, *([int(n) for n in one.split("_")] for one in (body["from"], numbers)))
                case ["name-map", numbers] if re.fullmatch(NUMBERS, numbers):
                    return editor.write_name_map([int(n) for n in numbers.split("_")], body["stamp"], body["areas"])
                case ["previews", "choose", kind]:
                    return editor.choose_preview_tool(kind)
                case ["previews"]:
                    if not body["jerseys"] or not all(re.fullmatch(r"[0-9]{1,6}(?:_[0-9]{1,6}){2}", key) for key in body["jerseys"]):
                        raise ValueError
                    return editor.make_previews([tuple(map(int, key.split("_"))) for key in dict.fromkeys(body["jerseys"])])
                case ["songs", "player"]:
                    editor.music.player.download()
                    return editor.songs()
                case ["songs", ("restore" | "undo") as what]:
                    return editor.change_songs(what, [int(slot) for slot in body["slots"]])
                case ["career-file"]:
                    return {"chosen": editor.use_career_file(body.get("path")), **editor.state()}
                case ["pasted-stats", number]:
                    return editor.pasted_stats(int(number), body["table"], body.get("leagues"), body.get("teams"))
            with editor.lock:
                match parts:
                    case ["player", number]:
                        answer = editor.open_roster().edit(int(number), body["changes"])
                    case ["team", team, "player", number]:
                        answer = editor.open_roster().set_member(int(team), int(number), body)
                    case ["team", team, *what]:
                        answer = editor.edit_team(int(team), what, body)
                    case ["arena", arena]:
                        answer = editor.edit_arena(int(arena), body["changes"])
                    case ["arena", arena, "look"]:
                        answer = editor.copy_arena_look(int(arena), body["from"], body["items"])
                    case ["loc"]:
                        answer = editor.edit_texts(body["changes"])
                    case ["transactions"]:
                        editor.open_roster().transactions.make(body["moves"])
                        answer = editor.open_roster().transactions.state()
                    case ["transactions", "undo"]:
                        editor.open_roster().transactions.undo()
                        answer = editor.open_roster().transactions.state()
                    case ["lines", team]:
                        answer = editor.open_roster().set_lines(int(team), body.get("spots"), body.get("dressed"))
                    case ["lines", team, "fill"]:
                        answer = editor.open_roster().fill_lines(int(team), bool(body.get("startOver")))
                    case ["copy"]:
                        answer = editor.copy_player(body["from"], body["to"], body["keys"])
                    case ["career", number]:
                        answer = editor.set_career(int(number), body)
                    case ["career-tool", "clear"]:
                        answer = editor.clear_careers(body["players"])
                    case ["career-tool"]:
                        answer = editor.update_careers(body["picks"])
                    case ["fhm", "import"]:
                        answer = {"player": editor.import_person(body["person"], body.get("year"), body["parts"],
                                                              body.get("over"), bool(body.get("sameAge")))}
                    case _:
                        raise LookupError
                return {**answer, "unsaved": editor.state()["unsaved"]}

        def _answer(self, work):
            try:
                answer = work()
                if isinstance(answer, bytes):
                    self._send(200, answer, "audio/wav")
                else:
                    self._json(answer)
            except LookupError as ex:
                self._error(404 if type(ex) is LookupError else 400,
                            "Not found." if type(ex) is LookupError else "Bad request.")
            except (RosterError, EditError, FolderError) as ex:
                self._error(422, str(ex))
            except (Unsaved, ChangedOnDisk) as ex:
                self._json({"error": str(ex), "confirm": True}, 409)
            except SaveError as ex:
                self._error(500, str(ex))
            except PickerUnavailable as ex:
                self._error(501, str(ex))
            except (ValueError, TypeError, AttributeError):
                self._error(400, "Bad request.")

        def do_POST(self):
            if not self._allowed():
                return
            length = int(self.headers.get("Content-Length") or 0)
            url = urlsplit(self.path)
            most = MAX_SONG if url.path == "/api/song" else MAX_PHOTO if self.path.startswith("/api/card/") else MAX_RINGS if self.path.startswith("/api/ring/") else MAX_BODY
            if not 0 < length <= most:
                self.close_connection = True
                return self._error(400, "Bad request.")
            raw = self.rfile.read(length)

            def work():
                if url.path == "/api/song":  # the sound itself, as it's too long for JSON
                    about = {key: values[0].strip() for key, values in parse_qs(url.query).items()}
                    slots = [int(slot) for slot in about["slots"].split(",")]
                    return editor.put_song(slots, raw, about.get("title", "")[:80], about.get("artist", "")[:80])
                body = json.loads(raw)
                if not isinstance(body, dict):
                    raise ValueError
                return self._post(self.path.split("/")[2:] if self.path.startswith("/api/") else [], body)
            self._answer(work)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server
