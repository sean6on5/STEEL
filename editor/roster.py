"""Reads players, teams and arenas out of an NHL Legacy roster file."""

import struct
from datetime import date

from eadb import EADatabase

from . import fields as f


class RosterError(Exception):
    """The file can't be used. The message is written for the person."""


def _league_key(team):
    added = team.get_int("xMjj") or 0
    if added >= f.FIRST_ADDED_LEAGUE:
        return f"added-{added}"
    return str(team.get_int("iIBl"))


def _league_label(key):
    if key.startswith("added-"):
        number = key.split("-")[1]
        return f"L{number}", f"Added league {number}"
    return f.LEAGUES.get(int(key), (f"G{key}", f"League group {key}"))


def _league_sort(key):
    if key.startswith("added-"):
        return (1, int(key.split("-")[1]))
    number = int(key)
    if number in f.LEAGUE_ORDER:
        # Special and custom teams go after leagues added by mods.
        return (2 if number in (35, 48) else 0, f.LEAGUE_ORDER.index(number))
    return (1, 1000 + number)


def _color(record, codes):
    return "#" + "".join(f"{record.get_int(code) or 0:02x}" for code in codes)


def _birth_date(bio):
    # Month and day are both stored from 0: Gretzky, January 26, is month 0, day 25.
    try:
        return date(f.YEAR_OFFSET + bio.get_int("qFnd"), bio.get_int("JKLp") + 1,
                    bio.get_int("Kswi") + 1).isoformat()
    except (TypeError, ValueError):
        return None


class Roster:
    def __init__(self, path):
        self.path = path
        self.db = EADatabase()
        try:
            self.db.load(path)
        except OSError as ex:
            raise RosterError(f"Couldn't open the file: {ex.strerror or ex}") from ex
        except (ValueError, IndexError, struct.error) as ex:
            raise RosterError(
                "This isn't a roster in DB format. If it's the SYS-DATA file from a save, "
                "extract the roster DB from it first.") from ex

        missing = [name for code, name in f.REQUIRED_TABLES.items()
                   if self.db.get_table(code) is None]
        if missing:
            raise RosterError("This is an EA database, but not an NHL Legacy roster. "
                              "Missing tables: " + ", ".join(missing) + ".")

        self._bios = self._by_id(f.BIOS)
        self._skaters = self._by_id(f.SKATER_AI)
        self._goalies = self._by_id(f.GOALIE_AI)
        self.arenas = self._read_arenas()
        self.leagues, self.teams = self._read_teams()
        self.memberships = self._read_memberships()
        self.players, self.empty_slots = self._read_players()

    def _records(self, table):
        return self.db.get_table(table).records

    def _by_id(self, table):
        return {r.get_int("wBIz"): r for r in self._records(table)}

    def _read_arenas(self):
        return [{
            "id": r.get_int("vfEq"),
            "name": r.get("bAFc").strip(),
            "city": r.get("bhQD").strip(),
            "capacity": r.get_int("wCAJ"),
            "attendance": r.get_int("TiNo"),
        } for r in self._records(f.ARENAS)]

    def _read_teams(self):
        arena_ids = {a["id"] for a in self.arenas}
        teams = []
        for r in self._records(f.TEAMS):
            arena = r.get_int("buDa")
            teams.append({
                "id": r.get_int("vfEq"),
                "name": r.get("YmkJ").strip() or r.get("QNTI").strip() or "Unnamed team",
                "city": r.get("QNTI").strip(),
                "abbr": r.get("xsnn").strip(),
                "league": _league_key(r),
                "arena": arena if arena in arena_ids else None,
                "colors": [_color(r, ("ZXmA", "Mqej", "EUWQ")),
                           _color(r, ("XLfd", "iCHm", "qEvF"))],
            })
        leagues = []
        for key in sorted({t["league"] for t in teams}, key=_league_sort):
            short, name = _league_label(key)
            leagues.append({"id": key, "short": short, "name": name})
        return leagues, teams

    def _index_to_player(self):
        """Roster and free agent rows point at Player Index, which holds the player ID."""
        return {r.get_int("vfEq"): r.get_int("ykFq") for r in self._records(f.PLAYER_INDEX)}

    def _read_memberships(self):
        """Every (team, player) pair. A player can be on several teams at once."""
        lookup = self._index_to_player()
        rows = []
        for r in self._records(f.ROSTERS):
            player = lookup.get(r.get_int("XSWT"))
            if player in self._bios:
                rows.append({
                    "team": r.get_int("dXSB"),
                    "player": player,
                    "jersey": r.get_int("sVRt"),
                    "captaincy": f.CAPTAINCY.get(r.get_int("mCcl")),
                })
        return rows

    def _read_players(self):
        lookup = self._index_to_player()
        free_agents = {lookup.get(r.get_int("XSWT")) for r in self._records(f.FREE_AGENTS)}
        team_ids = {t["id"] for t in self.teams}
        players, empty = [], 0
        for pid, bio in self._bios.items():
            first, last = bio.get("HdeP").strip(), bio.get("QbMR").strip()
            if not first and not last:
                empty += 1  # unused created-player slot
                continue
            # Player Bios stores Teams.vfEq + 1, with 0 for no team.
            team = (bio.get_int("dXSB") or 0) - 1
            team = team if team in team_ids else None
            weight = bio.get_int("sNZW")
            nationality = bio.get_int("Lelh")
            ratings = self._goalies.get(pid) or self._skaters.get(pid)
            players.append({
                "id": pid,
                "first": first,
                "last": last,
                "pos": f.POSITIONS.get(bio.get_int("vjla"), "?"),
                "hand": "R" if bio.get_int("GRkp") else "L",
                "jersey": bio.get_int("sVRt"),
                "height": (bio.get_int("ypBQ") or 0) + f.HEIGHT_OFFSET,
                "weight": weight + f.WEIGHT_OFFSET if weight else None,
                "born": _birth_date(bio),
                "birthplace": bio.get("MFzJ").strip(),
                "nation": None if nationality == f.NO_NATIONALITY
                          else f.NATIONALITIES.get(nationality, f"Country {nationality}"),
                "overall": ratings.get_int("eWUF") + f.RATING_OFFSET if ratings else None,
                "team": team,
                "freeAgent": team is None and pid in free_agents,
            })
        return players, empty

    def index(self):
        """Everything the browser needs to list, search and cross-link."""
        return {
            "leagues": self.leagues,
            "teams": self.teams,
            "arenas": self.arenas,
            "players": self.players,
            "memberships": self.memberships,
        }

    def ratings(self, player_id):
        """Rating groups for one player, or None if the player isn't in the roster."""
        if player_id not in self._bios:
            return None
        goalie = self._goalies.get(player_id)
        record = goalie or self._skaters.get(player_id)
        if record is None:
            return []
        layout = f.GOALIE_RATINGS if goalie else f.SKATER_RATINGS
        return [{"name": group,
                 "ratings": [{"name": label, "value": record.get_int(code) + f.RATING_OFFSET}
                             for code, label in items]}
                for group, items in layout]
