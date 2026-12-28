"""Real career statistics from Franchise Hockey Manager season exports.

Every export holds whole careers, not just its own season. So the newest is read first,
and older ones only add people it doesn't have. The result is kept in one small database,
because reading a century of exports takes a while.
"""

import csv
import io
import json
import re
import sqlite3
import threading
import unicodedata
from collections import defaultdict
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

from .career import PHASES, with_totals

FOLDER = "FHM Season Exports"
VERSION = 1
LEAGUES = ("NHL", "AHL")
TEAM_ROOM = 11  # letters the game has for a season's teams
# Where nhlng.db writes a team another way than FHM does.
GAME_TEAMS = {"WAS": "WSH", "LAK": "LA", "SJS": "SJ", "TBL": "TB", "NSH": "NAS", "CBS": "CBJ", "ARZ": "ARI"}
# FHM numbers these NHL clubs the same way in every export, so each season's own export
# has the name of the time: 19 is Atlanta in 1975 and Calgary in 1996.
FIXED_TEAMS = 36
# From 2005-06 games no longer end in ties. FHM's extra column is overtime losses from
# then on, which the game counts as losses.
LAST_YEAR_WITH_TIES = 2004
LETTERS = str.maketrans({"ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ß": "ss", "æ": "ae", "Æ": "AE"})


def fold(text):
    """Lowercase letters only, so "Pálffy" and "PALFFY" match."""
    plain = unicodedata.normalize("NFD", text.translate(LETTERS)).lower()
    return " ".join(re.sub(r"[^a-z ]", "", plain.replace("-", " ")).split())


def _rows(path):
    try:
        raw = path.read_bytes()
    except OSError:
        return
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    lines = csv.reader(io.StringIO(text), delimiter=";", quoting=csv.QUOTE_NONE)
    # Some exports write "Team Id" where others write "TeamId".
    header = [name.replace(" ", "").lower() for name in next(lines, [])]
    for line in lines:
        if len(line) >= len(header) - 1:
            yield dict(zip(header, line))


def _int(row, *names):
    for name in names:
        try:
            return int(float(row[name]))
        except (KeyError, ValueError, TypeError):
            continue
    return 0


def _iso(text):
    try:
        return date(*map(int, text.split("-"))).isoformat()
    except (ValueError, TypeError):
        return ""


def _stints(rows, goalie, teams, leagues):
    """One line per season and league, as the game keeps them. FHM has one per team, last team first."""
    seasons = {}
    for row in reversed(rows):
        league = leagues[row["leagueid"]]
        first_year = _int(row, "year")
        year = first_year + 1  # FHM names a season by its first year, the game by its last
        total = seasons.setdefault((year, league), defaultdict(int, teams=[]))
        # The game leaves the team out for AHL seasons.
        team = teams.get((first_year, row["teamid"])) or teams.get(row["teamid"]) if league == "NHL" else None
        if team and team not in total["teams"]:
            total["teams"].append(team)
        gp = _int(row, "gp")
        if goalie:
            losses, extra = _int(row, "l"), _int(row, "t/ol", "tol", "t", "ol")
            ties = extra if year <= LAST_YEAR_WITH_TIES else 0
            stats = {"gp": gp, "w": _int(row, "w"), "l": losses + extra - ties, "t": ties,
                     "so": _int(row, "so"), "ga": _int(row, "ga"), "sa": _int(row, "sa"),
                     "seconds": _int(row, "min")}
        else:
            stats = {"gp": gp, "g": _int(row, "g"), "a": _int(row, "a"), "pim": _int(row, "pim"),
                     "pm": _int(row, "+/-"), "sog": _int(row, "sog"), "ppg": _int(row, "ppg"),
                     "shg": _int(row, "shg"), "gwg": _int(row, "gwg")}
        for key, value in stats.items():
            total[key] += value
    found = []
    for (year, league), total in sorted(seasons.items()):
        if not total["gp"]:
            continue
        names = total.pop("teams")
        while len("-".join(names)) > TEAM_ROOM:
            names.pop()
        if goalie:
            total["min"] = round(total.pop("seconds") / 60)
        found.append(with_totals({"year": year, "league": league, "team": "-".join(names), **total}, goalie))
    return found


def _leagues(folder):
    return {row["leagueid"]: row["abbr"].strip() for row in _rows(folder / "league_data.csv")
            if row.get("abbr", "").strip() in LEAGUES}


def _teams(folder):
    """(team number, league number, abbreviation as the game writes it) for each team."""
    for row in _rows(folder / "team_data.csv"):
        name = row.get("abbr", "").strip()
        yield row["teamid"], row.get("leagueid"), GAME_TEAMS.get(name, name)


def _old_names(exports):
    """What each NHL club was called in each season."""
    names = {}
    for export in exports:
        nhl = {number for number, league in _leagues(export).items() if league == "NHL"}
        for team, league, name in _teams(export):
            if league in nhl and team.isdecimal() and int(team) < FIXED_TEAMS:
                names[int(export.name[:4]), team] = name
    return names


def _read_export(folder, seen, old_names):
    """Everyone in one export with an NHL or AHL career who isn't in `seen` yet."""
    people = {}
    for row in _rows(folder / "player_master.csv"):
        first, last = row.get("firstname", "").strip(), row.get("lastname", "").strip()
        born = _iso(row.get("dateofbirth", ""))
        key = (fold(f"{first} {last}"), born)
        if key[0] and key not in seen:
            seen.add(key)
            people[row["playerid"]] = {"first": first, "last": last, "born": born,
                                       "nation": row.get("nationality_one", "").strip()}
    if not people:
        return []
    leagues = _leagues(folder)
    teams = {**{team: name for team, _, name in _teams(folder)}, **old_names}
    careers = defaultdict(lambda: defaultdict(list))
    for role in ("skater", "goalie"):
        elsewhere = set()  # seasons in other leagues
        for phase, short in (("season", "rs"), ("playoffs", "po")):
            for retired in ("", "_retired"):
                for row in _rows(folder / f"player_{role}{retired}_career_stats_{short}.csv"):
                    if row.get("playerid") not in people:
                        continue
                    season = (row["playerid"], row.get("year"), row.get("teamid"))
                    if row.get("leagueid") not in leagues:
                        if phase == "season":
                            elsewhere.add(season)
                    # FHM files WHA playoffs under the NHL. The regular season tells them apart.
                    elif phase == "season" or season not in elsewhere:
                        careers[row["playerid"]][role, phase].append(row)
    found = []
    for number, career in careers.items():
        person = people[number]
        for role in ("skater", "goalie"):
            stats = {phase: _stints(career[role, phase], role == "goalie", teams, leagues) for phase in PHASES}
            if stats["season"] or stats["playoffs"]:
                found.append({**person, "goalie": role == "goalie", "stats": stats})
    return found


def _exports(folder):
    """Export folders, newest first."""
    if not folder.is_dir():
        return []
    return sorted((p for p in folder.iterdir()
                   if p.is_dir() and re.match(r"\d{4}-\d{4}", p.name) and (p / "player_master.csv").is_file()),
                  key=lambda p: p.name, reverse=True)


class Library:
    """Searchable careers from all exports. Reading them happens in the background."""

    def __init__(self, folder, cache):
        self.folder, self.cache = Path(folder), Path(cache)
        self.lock = threading.Lock()
        self.people = []
        self.state = {"state": "waiting", "done": 0, "total": 0, "message": ""}
        self.thread = None

    def status(self):
        return {**self.state, "people": len(self.people), "folder": str(self.folder)}

    def start(self):
        """Gets the careers ready, unless that has been done or is under way."""
        with self.lock:
            if self.state["state"] in ("reading", "ready"):
                return
            self.state = {"state": "reading", "done": 0, "total": 0, "message": ""}
            self.thread = threading.Thread(target=self._prepare, daemon=True)
            self.thread.start()

    def _prepare(self):
        try:
            exports = _exports(self.folder)
            if not exports:
                self.state = {"state": "missing", "done": 0, "total": 0, "message": ""}
                return
            signature = json.dumps([VERSION, str(self.folder)] + [
                [p.name, (info := (p / "player_master.csv").stat()).st_size, info.st_mtime_ns] for p in exports])
            if not self._load(signature):
                self._build(exports, signature)
                self._load(signature)
            self.state = {**self.state, "state": "ready"}
        except (OSError, sqlite3.Error, ValueError, KeyError, csv.Error) as ex:
            self.state = {**self.state, "state": "failed", "message": str(ex)}

    def _connect(self, path=None):
        return sqlite3.connect(path or self.cache)

    def _load(self, signature):
        if not self.cache.is_file():
            return False
        db = self._connect()
        try:
            stored = db.execute("SELECT value FROM about WHERE name = 'signature'").fetchone()
            if not stored or stored[0] != signature:
                return False
            self.people = [dict(zip(("id", "first", "last", "born", "nation", "goalie", "from", "to", "gp",
                                     "playoffs", "key", "lastKey"), row))
                           for row in db.execute("SELECT id, first, last, born, nation, goalie, start, stop, gp, "
                                                 "playoffs, key, lastkey FROM people")]
            return True
        except sqlite3.Error:
            return False
        finally:
            db.close()

    def _build(self, exports, signature):
        self.state = {**self.state, "total": len(exports)}
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        partial = self.cache.with_name(self.cache.name + ".partial")
        partial.unlink(missing_ok=True)
        db = self._connect(partial)
        try:
            db.executescript("""
                CREATE TABLE about (name TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE people (id INTEGER PRIMARY KEY, first TEXT, last TEXT, born TEXT, nation TEXT,
                    goalie INTEGER, start INTEGER, stop INTEGER, gp INTEGER, playoffs INTEGER,
                    key TEXT, lastkey TEXT, stats TEXT);""")
            seen, careers, old_names = set(), set(), _old_names(exports)
            for done, export in enumerate(exports):
                for person in _read_export(export, seen, old_names):
                    stats = json.dumps(person["stats"], separators=(",", ":"))
                    key = fold(f"{person['first']} {person['last']}")
                    # The same person can have another birth date in an older export.
                    same = (key, stats)
                    if same in careers:
                        continue
                    careers.add(same)
                    rows = person["stats"]["season"] + person["stats"]["playoffs"]
                    db.execute("INSERT INTO people VALUES (NULL,?,?,?,?,?,?,?,?,?,?,?,?)", (
                        person["first"], person["last"], person["born"], person["nation"], person["goalie"],
                        min(r["year"] for r in rows) - 1, max(r["year"] for r in rows),
                        sum(r["gp"] for r in person["stats"]["season"]),
                        sum(r["gp"] for r in person["stats"]["playoffs"]), key, fold(person["last"]), stats))
                self.state = {**self.state, "done": done + 1}
            db.execute("INSERT INTO about VALUES ('signature', ?)", (signature,))
            db.commit()
        finally:
            db.close()
        partial.replace(self.cache)

    def suggest(self, first, last, born, goalie, query="", limit=200):
        """Likely matches first, then anyone the search finds. Without a search, only likely ones."""
        name, surname, words = fold(f"{first} {last}"), fold(last), fold(query).split()
        found = []
        for person in self.people:
            if bool(person["goalie"]) != goalie:
                continue
            if words and not all(word in person["key"] for word in words):
                continue
            rank = self._rank(person, name, surname, born)
            if rank or words:
                found.append((rank or 7, -person["gp"], person))
        found.sort(key=lambda item: item[:2])
        why = {1: "Same name and birth date", 2: "Same name", 3: "Similar name, same birth date",
               4: "Similar name", 5: "Same last name and birth year", 6: "Same last name"}
        return [{**{k: v for k, v in person.items() if k not in ("key", "lastKey")},
                 "why": why.get(rank, ""), "recommended": 0 < rank <= 5}
                for rank, _, person in found[:limit]]

    @staticmethod
    def _rank(person, name, surname, born):
        same_day = bool(born) and person["born"] == born
        same_year = bool(born) and person["born"][:4] == born[:4]
        if person["key"] == name:
            return 1 if same_day else 2
        same_last = person["lastKey"] == surname
        if not same_last and not same_day and person["key"][:1] != name[:1]:
            return 0
        # Alex and Alexander, or Mitch and Mitchell.
        if same_last and person["key"][:3] == name[:3]:
            return 4
        # Only compare letter by letter when something else already agrees. It's slow.
        if same_last and same_day:
            return 3
        close = 0
        if abs(len(person["key"]) - len(name)) <= 4 and (same_last or same_day or person["lastKey"][:2] == surname[:2]):
            close = SequenceMatcher(None, person["key"], name).ratio()
        if same_day and close >= 0.6:
            return 3
        if close >= 0.85:
            return 4
        return 5 if same_last and same_year else 6 if same_last else 0

    def stats(self, number):
        if self.state["state"] != "ready":
            return None
        db = self._connect()
        try:
            row = db.execute("SELECT stats FROM people WHERE id = ?", (number,)).fetchone()
        finally:
            db.close()
        return json.loads(row[0]) if row else None
