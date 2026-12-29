"""Real players from Franchise Hockey Manager season exports: who they are, how good they were
each season, and their career statistics.

Every export holds whole careers, not just its own season. So the newest is read first,
and older ones only add people it doesn't have, and everyone's ratings for that season. The result is kept in one small database,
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

from . import convert
from .career import PHASES, with_totals

FOLDER = "FHM Season Exports"
PREPARED = "fhm-players.db"  # what was read from them, ready to use
VERSION = 4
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
# The ratings that are kept, all from 0 to 27 or so.
SKILLS = ("g", "ld", "rd", "lw", "c", "rw", "aggression", "bravery", "determination", "leadership", "temperament",
          "mentaltoughness", "goaliestamina", "acceleration", "agility", "balance", "speed", "stamina", "strength",
          "fighting", "gettingopen", "passing", "puckhandling", "shootingaccuracy", "shootingrange", "offensiveread",
          "checking", "faceoffs", "hitting", "positioning", "shotblocking", "stickchecking", "defensiveread",
          "gpositioning", "gpassing", "gpokecheck", "blocker", "glove", "rebound", "recovery", "gpuckhandling",
          "lowshots", "gskating", "reflexes", "shooting")
STARS = ("ability", "potential")  # half stars, up to 5
# People who never played in the NHL or AHL are kept if they were this good, or could be.
PROSPECT = 2.5
NHL_DRAFTS = ("NHL Entry Draft", "NHL Amateur Draft")
LETTERS = str.maketrans({"ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ß": "ss", "æ": "ae", "Æ": "AE"})


def fold(text):
    """Lowercase letters only, so "Pálffy" and "PALFFY" match."""
    plain = unicodedata.normalize("NFD", text.translate(LETTERS)).lower()
    return " ".join(re.sub(r"[^a-z ]", "", plain.replace("-", " ")).split())


def _lines(path):
    """The column names, then each line that has them all."""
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
    yield header
    for line in lines:
        if len(line) >= len(header) - 1:
            yield line


def _rows(path):
    lines = _lines(path)
    header = next(lines, None)
    for line in lines:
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


def _straighten(rows):
    """FHM's 2023-24 playoffs are in the wrong columns: +/- holds points, PP G penalty minutes,
    and so on. The season is recognized by +/- being goals plus assists for everyone."""
    seasons = defaultdict(list)
    for row in rows:
        seasons[row["year"], row["leagueid"]].append(row)
    for played in seasons.values():
        if len(played) >= 20 and all(_int(r, "+/-") == _int(r, "g") + _int(r, "a") for r in played):
            for r in played:
                r.update({"+/-": r["pim"], "pim": r["ppg"], "ppg": r["shg"], "shg": r["sha"], "sog": r["sb"]})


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


def _person(row):
    return {"first": row.get("firstname", "").strip(), "last": row.get("lastname", "").strip(),
            "born": _iso(row.get("dateofbirth", "")),
            "nation": row.get("nationality_one", "").strip(),
            "bio": {"height": _int(row, "height"), "weight": _int(row, "weight"),
                    "city": row.get("birthcity", "").strip(), "region": row.get("birthstate", "").strip(),
                    "nations": [name for key in ("nationality_one", "nationality_two", "nationality_three")
                                if (name := row.get(key, "").strip())],
                    "hand": row.get("hand", "").strip()}}


def _drafts(folder, people):
    """Where each person was picked in the NHL draft. The last time counts."""
    nhl = {row["draftid"] for row in _rows(folder / "draft_index.csv")
           if row.get("draftname", "").startswith(NHL_DRAFTS)}
    found = {}
    for row in _rows(folder / "draft_info.csv"):
        if row.get("playerid") in people and row.get("draftid") in nhl:
            # The newest export misspells the team column.
            pick = {"year": _int(row, "year"), "round": _int(row, "round"), "pick": _int(row, "overall"),
                    "team": row.get("team", row.get("tam", ""))}
            if pick["year"] >= found.get(row["playerid"], pick)["year"]:
                found[row["playerid"]] = pick
    return found


def _ratings(folder, wanted):
    """(player number, ratings) for the people in `wanted`, and for anyone else good enough."""
    lines = _lines(folder / "player_ratings.csv")
    header = next(lines, [])
    if not set(SKILLS + STARS) <= set(header):
        return
    ability, potential = (header.index(name) for name in STARS)
    skills, stars = [header.index(name) for name in SKILLS], [ability, potential]
    for line in lines:
        try:
            if line[0] in wanted or max(float(line[ability]), float(line[potential])) >= PROSPECT:
                yield line[0], bytes([min(255, int(float(line[i] or 0))) for i in skills]
                                     + [round(float(line[i] or 0) * 10) for i in stars])
        except (ValueError, IndexError):
            continue


def unpack(ratings):
    values = dict(zip(SKILLS + STARS, ratings))
    return {**values, **{name: values[name] / 10 for name in STARS}}


def _read_export(folder, everyone, seen, old_names):
    """Everyone in one export with an NHL or AHL career who isn't in `seen` yet."""
    people = {}
    for number, person in everyone.items():
        if person["key"] not in seen:
            seen.add(person["key"])
            people[number] = person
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
    _straighten([row for career in careers.values() for row in career["skater", "playoffs"]])
    found = []
    for number, career in careers.items():
        person = people[number]
        for role in ("skater", "goalie"):
            stats = {phase: _stints(career[role, phase], role == "goalie", teams, leagues) for phase in PHASES}
            if stats["season"] or stats["playoffs"]:
                found.append({**person, "number": number, "goalie": role == "goalie", "stats": stats})
    return found


def _exports(folder):
    """Export folders, newest first."""
    if not folder.is_dir():
        return []
    return sorted((p for p in folder.iterdir()
                   if p.is_dir() and re.match(r"\d{4}-\d{4}", p.name) and (p / "player_master.csv").is_file()),
                  key=lambda p: p.name, reverse=True)


def _sizes(export):
    """Changes when an export is replaced, but not when it's copied to another computer."""
    return [(export / name).stat().st_size for name in ("player_master.csv", "player_ratings.csv")
            if (export / name).is_file()]


def nhl_only(stats):
    return {phase: [row for row in stats[phase] if row["league"] == "NHL"] for phase in PHASES}


def nhl_span(stats):
    """The years and games of an NHL career, or None without one."""
    years = [row["year"] for phase in PHASES for row in stats[phase]]
    return {"from": min(years) - 1, "to": max(years), "gp": sum(row["gp"] for row in stats["season"])} if years else None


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
            here = {p.name: _sizes(p) for p in exports}
            read = self._read_before()
            # The ready-made file is enough without the exports it came from. It's only made again
            # when a season was added or replaced, and only if that loses none of the others.
            if read is None or (set(read) <= set(here) and here != read):
                if not exports:
                    self.state = {"state": "missing", "done": 0, "total": 0, "message": ""}
                    return
                self._build(exports, here)
            self._load()
            self.state = {**self.state, "state": "ready"}
        except (OSError, sqlite3.Error, ValueError, KeyError, csv.Error) as ex:
            self.state = {**self.state, "state": "failed", "message": str(ex)}

    def _connect(self, path=None):
        return sqlite3.connect(path or self.cache)

    def _read_before(self):
        """The exports the prepared file was made from, or None if there is no usable file."""
        if not self.cache.is_file():
            return None
        db = self._connect()
        try:
            version, exports = (db.execute("SELECT value FROM about WHERE name = ?", (name,)).fetchone()
                                for name in ("version", "exports"))
            return json.loads(exports[0]) if version[0] == str(VERSION) else None
        except (sqlite3.Error, TypeError):
            return None
        finally:
            db.close()

    def _load(self):
        db = self._connect()
        try:
            self.people = [dict(zip(("id", "first", "last", "born", "nation", "goalie", "from", "to", "gp",
                                     "playoffs", "key", "lastKey", "pos"), row))
                           for row in db.execute("SELECT id, first, last, born, nation, goalie, start, stop, gp, "
                                                 "playoffs, key, lastkey, pos FROM people")]
        finally:
            db.close()

    def _build(self, exports, sizes):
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
                    key TEXT, lastkey TEXT, pos INTEGER, bio TEXT, stats TEXT);
                CREATE TABLE ratings (person INTEGER, year INTEGER, skills BLOB, PRIMARY KEY (person, year))
                    WITHOUT ROWID;""")
            old_names = _old_names(exports)
            seen, ids = set(), {}  # (name and birth date, goalie) to the number here
            careers = {}
            for done, export in enumerate(exports):
                self._add_export(db, export, seen, ids, careers, old_names)
                self.state = {**self.state, "done": done + 1}
            # People without a career have the seasons they were rated in.
            db.execute("""UPDATE people SET start = (SELECT min(year) - 1 FROM ratings WHERE person = id),
                                            stop = (SELECT max(year) FROM ratings WHERE person = id)
                          WHERE start IS NULL""")
            db.executemany("INSERT INTO about VALUES (?, ?)", [("version", str(VERSION)), ("exports", json.dumps(sizes))])
            db.commit()
        finally:
            db.close()
        partial.replace(self.cache)

    @staticmethod
    def _add_export(db, export, seen, ids, careers, old_names):
        everyone = {}
        for row in _rows(export / "player_master.csv"):
            person = _person(row)
            person["name"] = fold(f"{person['first']} {person['last']}")
            person["key"] = person["name"], person["born"]
            if person["name"]:
                everyone[row["playerid"]] = person
        found = _read_export(export, everyone, seen, old_names)
        known = {number for number, person in everyone.items()
                 if (person["key"], False) in ids or (person["key"], True) in ids}
        ratings = list(_ratings(export, known | {person["number"] for person in found}))
        goalies = {number: skills[0] >= convert.GOALIE_FROM for number, skills in ratings}
        there = {(person["number"], person["goalie"]) for person in found}
        nothing = {phase: [] for phase in PHASES}
        found += [{**everyone[number], "number": number, "goalie": goalie, "stats": nothing}
                  for number, goalie in goalies.items()
                  if number in everyone and number not in known and (number, goalie) not in there
                  and (number, not goalie) not in there]
        drafts = _drafts(export, {person["number"] for person in found})
        clubs = {int(team): name for team, _, name in _teams(export) if team.isdecimal() and int(team) < FIXED_TEAMS}

        for person in found:
            stats = json.dumps(person["stats"], separators=(",", ":"))
            rows = person["stats"]["season"] + person["stats"]["playoffs"]
            # The same person can have another birth date in an older export.
            same = (person["name"], stats if rows else person["born"][:4], person["goalie"])
            if same not in careers:
                pick = drafts.get(person["number"])
                if pick:
                    team = int(pick["team"]) if pick["team"].isdecimal() else -1
                    pick["team"] = clubs.get(team) or old_names.get((pick["year"], str(team)), "")
                careers[same] = db.execute("INSERT INTO people VALUES (NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    person["first"], person["last"], person["born"], person["nation"], person["goalie"],
                    min(r["year"] for r in rows) - 1 if rows else None, max(r["year"] for r in rows) if rows else None,
                    sum(r["gp"] for r in person["stats"]["season"]),
                    sum(r["gp"] for r in person["stats"]["playoffs"]), person["name"], fold(person["last"]),
                    4 if person["goalie"] else None, json.dumps({**person["bio"], "draft": pick}), stats)).lastrowid
            ids[person["key"], person["goalie"]] = careers[same]

        year = int(export.name[:4]) + 1
        for number, skills in ratings:
            person = everyone.get(number)
            here = person and ids.get((person["key"], goalies[number]))
            if here:
                db.execute("INSERT OR IGNORE INTO ratings VALUES (?, ?, ?)", (here, year, skills))
                db.execute("UPDATE people SET pos = ? WHERE id = ? AND pos IS NULL",
                           (convert.position(unpack(skills)), here))

    def suggest(self, first, last, born, goalie, query="", limit=200, everyone=False):
        """Likely matches first, then anyone the search finds. Without a search, only likely ones.
        Only people with a career who play the same way are listed, unless `everyone` is set."""
        name, surname, words = fold(f"{first} {last}"), fold(last), fold(query).split()
        found = []
        for person in self.people:
            if not everyone and (bool(person["goalie"]) != goalie or person["gp"] + person["playoffs"] == 0):
                continue
            if words and not all(word in person["key"] for word in words):
                continue
            rank = self._rank(person, name, surname, born)
            if rank or words:
                found.append((rank or 7, bool(person["goalie"]) != goalie, -person["gp"], person))
        found.sort(key=lambda item: item[:3])
        why = {1: "Same name and birth date", 2: "Same name", 3: "Similar name, same birth date",
               4: "Similar name", 5: "Same last name and birth year", 6: "Same last name"}
        return [{**{k: v for k, v in person.items() if k not in ("key", "lastKey")},
                 "why": why.get(rank, ""), "recommended": 0 < rank <= 5}
                for rank, _, _, person in found[:limit]]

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

    def nhl_people(self, people, everyone=False):
        """The people given, with only their NHL years and games. Those without any are left out,
        unless `everyone` is set."""
        stats = self.nhl_stats({person["id"] for person in people})
        spans = {number: nhl_span(career) for number, career in stats.items()}
        return [{**person, **(spans[person["id"]] or {"gp": 0})} for person in people if everyone or spans[person["id"]]]

    def nhl_stats(self, numbers):
        """{person: their NHL seasons} for the people asked for. Unknown ones are left out."""
        db = self._connect()
        try:
            return {number: nhl_only(json.loads(stats)) for number, stats in db.execute("SELECT id, stats FROM people")
                    if number in numbers}
        finally:
            db.close()

    def person(self, number):
        """Everything there is on one person, with their ratings by the year each season ended."""
        if self.state["state"] != "ready":
            return None
        db = self._connect()
        try:
            row = db.execute("SELECT first, last, born, goalie, bio, stats FROM people WHERE id = ?", (number,)).fetchone()
            seasons = db.execute("SELECT year, skills FROM ratings WHERE person = ? ORDER BY year", (number,)).fetchall()
        finally:
            db.close()
        return row and {"first": row[0], "last": row[1], "born": row[2], "goalie": bool(row[3]), **json.loads(row[4]),
                        "stats": json.loads(row[5]), "ratings": {year: unpack(skills) for year, skills in seasons}}
