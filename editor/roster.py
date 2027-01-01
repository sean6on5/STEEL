"""An open NHL Legacy roster: lists its players, teams and arenas, and edits players."""

import struct
from collections import Counter
from datetime import date

from . import fields as f
from . import gear, lines, models
from . import player_form as form
from .arena_data import ArenaData
from .dbfile import DbFile
from .gamefiles import GEAR_KEYS
from .overall import estimate
from .player_form import EditError
from .teams import Teams
from .transactions import Transactions

MOST_OWNERS = 3  # a mask paint that more teams have belongs to none of them


class RosterError(Exception):
    """The file can't be used. The message is written for the person."""


def _numbered(teams):
    """Whether Teams.xMjj has the game's leagues, so that it goes before the group. It does if other leagues than the
    NHL have their own number, or if a mod made leagues by moving NHL teams, such as one for each decade. Some
    converters put everyone but the NHL in 15."""
    own = {(number, group) for number, group in enumerate(f.GAME_LEAGUES) if group}
    return (any((team.get_int("xMjj"), team.get_int("iIBl")) in own for team in teams)
            or len({team.get_int("xMjj") for team in teams if team.get_int("iIBl") == 0} & set(range(len(f.GAME_LEAGUES)))) > 1)


def _league_key(team, numbered):
    """A league is known by its number in f.LEAGUES, or by "game-" and its Teams.xMjj if it isn't there. Teams a mod
    took out of every league are in "none"."""
    number, group = team.get_int("xMjj") or 0, team.get_int("iIBl")
    if number >= f.FIRST_ADDED_LEAGUE:
        return f"added-{number}"
    if number in f.MORE_GAME_LEAGUES:
        return f"game-{number}"
    if numbered and number < len(f.GAME_LEAGUES):
        return str(f.GAME_LEAGUES[number])
    return str(group) if not numbered or group in f.OTHER_TEAMS else "none"


def _league_label(key):
    if key == "none":
        return "(none)", "(none)"
    if key.startswith("added-"):
        number = key.split("-")[1]
        return f"L{number}", f"Added league {number}"
    if key.startswith("game-"):
        return f.MORE_GAME_LEAGUES[int(key.split("-")[1])]
    return f.LEAGUES.get(int(key), (f"G{key}", f"League group {key}"))


def _league_number(key):
    """What Teams.xMjj is in the game for a league, or None if it has no number of its own."""
    if key == "none" or key == "48":
        return f.NO_LEAGUE
    if "-" in key:
        return int(key.split("-")[1])
    return f.GAME_LEAGUES.index(int(key)) if int(key) in f.GAME_LEAGUES else None


def _league_sort(key):
    """The game's own order, then leagues added by mods, teams in none, and last the special and custom ones."""
    if key == "none":
        return 2, 0
    if key.startswith("added-"):
        return 1, int(key.split("-")[1])
    if key.startswith("game-"):
        return 0, int(key.split("-")[1])
    number = int(key)
    if number in f.LEAGUE_ORDER:
        return 3 if number in f.OTHER_TEAMS else 0, f.LEAGUE_ORDER.index(number)
    return 1, 1000 + number


def _color(record, codes):
    return "#" + "".join(f"{record.get_int(code) or 0:02x}" for code in codes)


def _brand(name):
    """The first word of a name in the game's lists, which writes most brands in capitals: VAUGHN V6 is Vaughn.
    SHER-WOOD is Sherwood in the lists in csv."""
    word = name.split()[0].replace("SHER-WOOD", "SHERWOOD")
    return word.title().replace("'S", "'s") if len(word) > 3 and word.isupper() else word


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
        self.db = DbFile()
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
        self._gear = {False: self._by_id(f.SKATER_GEAR), True: self._by_id(f.GOALIE_GEAR)}
        self._schema = {goalie: self._describe(goalie) for goalie in (False, True)}
        self.arenas = self._read_arenas()
        self.leagues, self.teams = self._read_teams()
        self.memberships = self._read_memberships()
        self.players, self.empty_slots = self._read_players()
        self.transactions = Transactions(self)
        self.team_data = Teams(self)
        self.arena_data = ArenaData(self)
        self._match_styles()

    def _records(self, table):
        return self.db.get_table(table).records

    def _by_id(self, table):
        if self.db.get_table(table) is None:
            return {}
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
        numbered = _numbered(self._records(f.TEAMS))
        for r in self._records(f.TEAMS):
            arena = r.get_int("buDa")
            teams.append({
                "id": r.get_int("vfEq"),
                "name": r.get("YmkJ").strip() or r.get("QNTI").strip() or "Unnamed team",
                "city": r.get("QNTI").strip(),
                "abbr": r.get("xsnn").strip(),
                "league": _league_key(r, numbered),
                "group": r.get_int("iIBl"),
                "arena": arena if arena in arena_ids else None,
                "colors": [_color(r, ("ZXmA", "Mqej", "EUWQ")),
                           _color(r, ("XLfd", "iCHm", "qEvF"))],
            })
        # The game's own leagues are there without teams too, so that it's clear which ones are free.
        always = {*map(str, f.GAME_LEAGUES), *(f"game-{number}" for number in f.MORE_GAME_LEAGUES)}
        leagues = []
        for key in sorted(always | {t["league"] for t in teams}, key=_league_sort):
            short, name = _league_label(key)
            leagues.append({"id": key, "number": _league_number(key), "short": short, "name": name})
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
        """Everyone with a name, and the IDs of the unused created-player slots."""
        lookup = self._index_to_player()
        self._free_agents = {lookup.get(r.get_int("XSWT")) for r in self._records(f.FREE_AGENTS)}
        self._team_ids = {t["id"] for t in self.teams}
        players, empty = [], []
        for pid, bio in self._bios.items():
            if bio.get("HdeP").strip() or bio.get("QbMR").strip():
                players.append(self._player(pid))
            else:
                empty.append(pid)
        return players, empty

    def _player(self, pid):
        bio = self._bios[pid]
        # Player Bios stores Teams.vfEq + 1, with 0 for no team.
        team = (bio.get_int("dXSB") or 0) - 1
        team = team if team in self._team_ids else None
        weight = bio.get_int("sNZW")
        nationality = bio.get_int("Lelh")
        ratings = self._goalies.get(pid) or self._skaters.get(pid)
        return {
            "id": pid,
            "first": bio.get("HdeP").strip(),
            "last": bio.get("QbMR").strip(),
            "pos": f.POSITIONS.get(bio.get_int("vjla"), "?"),
            "hand": "R" if bio.get_int("GRkp") else "L",
            "jersey": bio.get_int("sVRt"),
            "height": (bio.get_int("ypBQ") or 0) + f.HEIGHT_OFFSET,
            "weight": weight + f.WEIGHT_OFFSET if weight else None,
            "born": _birth_date(bio),
            "birthplace": bio.get("MFzJ").strip(),
            "nation": None if nationality == f.NO_NATIONALITY
                      else f.NATIONALITIES.get(nationality, f"Country {nationality}"),
            "overall": self._overall(ratings, bio.get_int("vjla")),
            "team": team,
            "freeAgent": team is None and pid in self._free_agents,
        }

    @staticmethod
    def _overall(record, position):
        if record is None:
            return None
        def rating(code):
            stored = record.get_int(code)
            return None if stored is None else stored + f.RATING_OFFSET
        return estimate(rating, position)

    def named_leagues(self, names):
        """The leagues with the names a mod gives them: {number in f.LEAGUES: name}."""
        renamed = {league["id"]: names[int(league["id"])] for league in self.leagues
                   if league["id"].isdecimal() and int(league["id"]) in names}
        shared = Counter(renamed.get(league["id"], league["name"]) for league in self.leagues)
        out = []
        for league in self.leagues:
            if name := renamed.get(league["id"]):
                # Mods often give every league they don't use the same name, so say which one it was.
                name = f"{name} ({league['short']})" if shared[name] > 1 else name
                league = {**league, "short": name, "name": name}
            out.append(league)
        return out

    def index(self, league_names=None):
        """Everything the browser needs to list, search and cross-link."""
        return {
            "leagues": self.named_leagues(league_names or {}),
            "teams": self.teams,
            "arenas": self.arenas,
            "players": self.players,
            "memberships": self.memberships,
        }

    # ── Editing players ────────────────────────────────────────────────────

    def _record(self, pid, table):
        """The player's row in one of the tables a player form uses, or None."""
        rows = {f.BIOS: self._bios, f.SKATER_AI: self._skaters, f.GOALIE_AI: self._goalies,
                f.SKATER_GEAR: self._gear[False], f.GOALIE_GEAR: self._gear[True]}[table]
        return rows.get(pid)

    def _bits(self, table, code):
        found = self.db.get_table(table)
        return next((x.bit_count for x in found.fields if x.name == code), None) if found else None

    def _describe(self, goalie):
        """The fields this file has. Older games lack some."""
        return {key: (field, bits) for key, field in form.schema_fields(goalie).items()
                if (bits := self._bits(field.table, field.code))}

    def is_goalie(self, pid):
        return self._bios[pid].get_int("vjla") == 4

    def find(self, pid):
        if pid not in self._bios:
            raise EditError("That player isn't in this roster.")
        return self._bios[pid]

    def full_name(self, pid):
        bio = self.find(pid)
        return f"{bio.get('HdeP')} {bio.get('QbMR')}".strip()

    def schema(self, game=None, league_names=None):
        """Everything the page needs to draw the player and team tabs. `game` has the pictures from the person's own game."""
        pictures = gear.pictures()
        for kind, numbers in {**(game.available() if game else {})}.items():
            pictures[kind] = sorted({*pictures.get(kind, []), *numbers}) if kind not in ("mask", "jersey", *GEAR_KEYS) else numbers
        groups = {False: f.SKATER_RATINGS, True: f.GOALIE_RATINGS}
        return {
            **{("goalie" if goalie else "skater"): {
                "fields": self.field_limits(goalie),
                "ratings": [{"name": name, "keys": [f"rating:{code}" for code, _ in items]}
                            for name, items in groups[goalie]],
            } for goalie in (False, True)},
            "traits": gear.items("traits"),
            "audio": gear.audio(),
            "lists": {**{name: self._with_new(gear.items(name), pictures.get(form.WORN_PICTURES.get(name))) for name in (
                          "stick", "sticktape", "skate", "tonguestyle", "glove", "helmet", "visorstyle",
                          "visortint", "jerseytuck")},
                      **self._team_lists(), **self._worn_lists(pictures, game.gear_names() if game else {})},
            "maskPaints": self._mask_paints(pictures, game.new_masks() if game else set()),
            "pictures": pictures,
            "textures": {kind: sorted({*numbers, *pictures.get(kind, [])}) for kind, numbers in gear.textures().items()},
            "models": models.available(),
            "colorZones": {part: len(zones) for part, zones in f.GOALIE_COLORS.items()},
            "faces": sorted(gear.faces()),
            "heads": self._real_heads(pictures),
            "slots": {("goalie" if goalie else "skater"): len(self._slots(goalie)) for goalie in (False, True)},
            "lines": lines.layout(self._line_codes()),
            "team": self.team_data.schema(league_names),
            "arena": self.arena_data.schema(),
        }

    def _team_lists(self):
        # Both store Teams.vfEq + 1, with 0 for no team. NHL team fields only reach team 30.
        none = [{"value": 0, "label": "None"}]
        def options(teams):
            return none + sorted(({"value": t["id"] + 1, "label": t["name"]} for t in teams),
                                 key=lambda o: o["label"])
        return {"nhlTeams": options(self._nhl_teams()),
                "juniorTeams": options(t for t in self.teams if t["group"] in f.JUNIOR_LEAGUES)}

    def team_gear(self, team):
        """The nine colors of a team's gloves and helmets. Variant 0 is the team's default, and rows for one brand
        only count if there are no others. The kinds a team has no colors for are left out.
        The table stores Teams.vfEq + 1, like Player Bios."""
        table = self.db.get_table(f.TEAM_GEAR)
        rows = [r for r in table.records if r.get_int("dXSB") == team + 1] if table else []
        found = {}
        for kind, number in f.TEAM_GEAR_KINDS.items():
            def rank(r):
                return r.get_int("FccT") != 0, r.get_int("TKWL") != 0, r.get_int("VhbR"), r.get_int("FccT")
            best = min((r for r in rows if r.get_int("jJpM") == number), key=rank, default=None)
            if best:
                found[kind] = [_color(best, codes) for codes in f.TEAM_GEAR_COLORS]
        return found

    def _nhl_teams(self):
        return [t for t in self.teams if t["id"] <= 30]

    def draft_teams(self):
        """The teams a draft team can be, by their number in that field."""
        return [{"value": t["id"] + 1, "abbr": t["abbr"]} for t in self._nhl_teams()]

    @staticmethod
    def _with_new(items, numbers):
        """A list, and the numbers the game has that nobody has named yet."""
        known = {item["value"] for item in items}
        return items + [{"value": n, "label": f"#{n} (not in the lists)"} for n in numbers or [] if n not in known]

    def _worn_lists(self, pictures, names, own=None):
        """Goalie gear by name, then what has none by number, with how many goalies wear it and one of them as a hint.
        `names` are the game's, and `own` the lists in csv, which go first."""
        if own is None:
            own = {name: gear.items(name) for name in set(form.WORN_NAMES.values())}
        rows = [(pid, r) for pid, r in self._gear[True].items() if pid in self._bios]
        best = {pid: self._overall(self._goalies.get(pid), 4) or 0 for pid, _ in rows}
        rows.sort(key=lambda row: -best[row[0]])
        masks = [tuple(map(int, mask.split("_"))) for mask in pictures.get("mask", [])]
        have = {**{name: pictures.get(kind, []) for name, kind in form.WORN_PICTURES.items()},
                "goalieMask": {paint for _, paint in masks}}
        lists = {}
        for name, code in form.WORN.items():
            values = [(r.get_int(code), pid) for pid, r in rows]
            count, example = Counter(v for v, _ in values), {}
            for value, pid in values:
                example.setdefault(value, self.full_name(pid))
            numbers = set(count) | set(have[name])
            named = {n: {"label": label, "brand": _brand(label)}
                     for n, label in names.get(form.WORN_PICTURES.get(name), {}).items()}
            named.update((item["value"], item) for item in own.get(form.WORN_NAMES.get(name), []))
            named = {n: item for n, item in named.items() if n in numbers}
            lists[name] = [{**item, "value": n, "label": f"{item['label']} (#{n})"}
                           for n, item in sorted(named.items(), key=lambda pair: (pair[1]["label"].lower(), pair[0]))]
            lists[name] += [{"value": n, "label": f"#{n}" + (
                f" ({example[n]})" if count[n] == 1 else f" ({example[n]} and {count[n] - 1} more)" if count[n] else "")}
                for n in sorted(numbers - set(named) - {None})]
        return lists

    def _mask_paints(self, pictures, added):
        """{style: options}. A paint is named for the team that has it in the Teams table. One that no team or many
        teams have is one of the game's create-a-player paints, or else one the mod added."""
        names = {t["id"]: t["name"] for t in self.teams}
        teams = {}  # {(style, paint): {team: whether its starter wears it}}
        for r in self._records(f.TEAMS):
            for style, codes in f.TEAM_MASKS.items():
                for code in codes:
                    owners = teams.setdefault((style, r.get_int(code)), {})
                    owners.setdefault(names[r.get_int("vfEq")], code == codes[0])
        wearers = {}
        for pid, r in self._gear[True].items():
            if pid in self._bios:
                wearers.setdefault((r.get_int("gcpj"), r.get_int("JOlt")), []).append(pid)
        have = {tuple(map(int, mask.split("_"))) for mask in pictures.get("mask", [])}
        listed = {}
        for style, paint in sorted(mask for mask in (have or teams.keys()) | wearers.keys() if None not in mask):
            # Without a mask, the paint is still one of the standard masks'.
            key = (0 if style == 8 else style, paint)
            owners, worn = teams.get(key, {}), wearers.get((style, paint), [])
            if 0 < len(owners) <= MOST_OWNERS:
                label = " / ".join(owners) + ("" if any(owners.values()) else " backup") + f" (#{paint})"
                rank = (0, label.lower())
            else:
                hint = f" ({self.full_name(worn[0])}" + (f" and {len(worn) - 1} more)" if len(worn) > 1 else ")") if worn else ""
                own = key in added and not owners
                label, rank = ("Added by your mod" if own else "Create-a-player") + f" #{paint}{hint}", (1 if own else 2, "")
            listed.setdefault(style, []).append((*rank, paint, label))
        return {style: [{"value": paint, "label": label} for *_, paint, label in sorted(rows)]
                for style, rows in listed.items()}

    def _real_heads(self, pictures):
        """Real players' heads, named by head.txt or else by who has them in this roster."""
        names = gear.face_names()
        known = set(gear.faces()) | set(names)
        drawn = set(pictures.get("head", []))
        for pid, bio in self._bios.items():
            head = bio.get_int("pPaD")
            if head and (head in known or head not in drawn):
                known.add(head)
                names.setdefault(head, self.full_name(pid))
        return [{"value": head, "label": names.get(head, "")} for head in sorted(known)]

    def player(self, pid):
        """Every editable value for one player."""
        bio = self.find(pid)
        goalie = self.is_goalie(pid)
        values = {}
        for key, (field, _) in self._schema[goalie].items():
            record = self._record(pid, field.table)
            if record:
                stored = record.get(field.code) if isinstance(field, form.Text) else record.get_int(field.code)
                values[key] = stored if isinstance(field, form.Text) else field.show(stored)
        values["born"] = _birth_date(bio)
        skill = self._record(pid, form.AI[goalie])
        if skill:
            slots = (skill.get_int(code) for code in form.TRAIT_SLOTS)
            values["traits"] = [trait for trait in slots if trait]
        wear = self._gear[True].get(pid) if goalie else None
        if wear:
            for part, zones in f.GOALIE_COLORS.items():
                for i, codes in enumerate(zones):
                    values[f"color:{part}:{i}"] = _color(wear, codes)
        return {
            "player": self._player(pid),
            "goalie": goalie,
            "values": values,
            "jerseys": {m["team"]: m["jersey"] for m in self.memberships if m["player"] == pid},
        }

    def edit(self, pid, changes):
        """Changes some of a player's values. If any of them is refused, none are made."""
        bio = self.find(pid)
        goalie = self.is_goalie(pid)
        if not isinstance(changes, dict):
            raise EditError("Bad request.")
        writes = []  # (record, code, stored value)
        for key, value in changes.items():
            writes += self._writes(pid, goalie, key, value)
        names = {code: value for record, code, value in writes if record is bio and code in ("HdeP", "QbMR")}
        if names and not any(names.get(code, bio.get(code)).strip() for code in ("HdeP", "QbMR")):
            raise EditError("A player needs a first or last name.")
        for record, code, value in writes:
            record.set(code, value if isinstance(value, str) else str(value))
        if writes:
            self.db.dirty = True
            self._refresh(pid)
        return self.player(pid)

    def card_of(self, pid):
        """The number of a player's card, or 0."""
        return self._bios[pid].get_int("lOnr") if "card" in self._schema[self.is_goalie(pid)] else 0

    def field_limits(self, goalie):
        """What each value of a skater or goalie may be, as the page gets it."""
        return {key: field.describe(bits) for key, (field, bits) in self._schema[goalie].items()}

    def _slots(self, goalie):
        """Unused created-player slots that have everything a player needs."""
        indexed = set(self._index_to_player().values())
        return [pid for pid in sorted(self.empty_slots)
                if self.is_goalie(pid) == goalie and pid in indexed and self._record(pid, form.AI[goalie])]

    def add(self, goalie, values):
        """Makes a new free agent out of an unused created-player slot. Returns the ID."""
        slots = self._slots(goalie)
        if not slots:
            raise EditError(f"There are no empty {'goalie' if goalie else 'skater'} slots left in this roster. "
                            "Import over a player you don't need instead.")
        pid = slots[0]
        self.edit(pid, values)
        self.empty_slots.remove(pid)
        table = self.db.get_table(f.FREE_AGENTS)
        row = self.db.new_record(table)
        row.set("XSWT", str(next(index for index, player in self._index_to_player().items() if player == pid)))
        self.db.replace_records(table, [*table.records, row])
        self._free_agents.add(pid)
        self.players.append(self._player(pid))
        return pid

    def _writes(self, pid, goalie, key, value):
        bio = self._bios[pid]
        kind, _, rest = key.partition(":")
        if key == "born":
            return [(bio, code, stored) for code, stored in form.store_date(value).items()]
        if key == "traits":
            return self._trait_writes(self._record(pid, form.AI[goalie]), value)
        if kind == "color":
            part, _, zone = rest.partition(":")
            zones = f.GOALIE_COLORS.get(part, [])
            wear = self._gear[True].get(pid) if goalie else None
            if not wear or not zone.isdecimal() or int(zone) >= len(zones):
                raise EditError("That color can't be changed.")
            try:
                rgb = bytes.fromhex(value.removeprefix("#"))
                assert len(rgb) == 3
            except (AttributeError, TypeError, ValueError, AssertionError):
                raise EditError("That isn't a color.") from None
            return [(wear, code, level) for code, level in zip(zones[int(zone)], rgb)]
        if kind == "jersey" and rest:
            rows = [r for r in self._roster_rows(pid) if str(r.get_int("dXSB")) == rest]
            if not rows:
                raise EditError("That player isn't on that team.")
            stored = form.CAREER["jersey"].store(value, 7)
            # The player's own row has the number from their own team.
            own = [(bio, "sVRt", stored)] if bio.get_int("dXSB") - 1 == int(rest) else []
            return own + [(r, "sVRt", stored) for r in rows]

        if key not in self._schema[goalie]:
            raise EditError(f"{key} can't be changed for this player.")
        field, bits = self._schema[goalie][key]
        record = self._record(pid, field.table)
        if record is None:
            raise EditError(f"This player has no {field.label.lower()} in the roster to change.")
        stored = field.store(value, bits)
        writes = [(record, field.code, stored)]
        if key == "position" and stored not in field.options:
            raise EditError("A skater can't be turned into a goalie.")
        if key == "jersey":
            # The game keeps a copy of the number on the player's own team.
            writes += [(r, "sVRt", stored) for r in self._roster_rows(pid)
                       if r.get_int("dXSB") == bio.get_int("dXSB") - 1]
        if key == "style":
            # The game's menus show the copy on each of the player's teams.
            writes += [(r, "QgFs", stored) for r in self._roster_rows(pid) if "QgFs" in r._fmap]
        if key == "junior" and self._bits(f.BIOS, "AEHM"):
            group = next((t["group"] for t in self.teams if t["id"] == stored - 1), None)
            number = f.JUNIOR_LEAGUES.get(group, f.NO_JUNIOR_LEAGUE)
            writes.append((bio, "AEHM", number))
        return writes

    @staticmethod
    def _trait_writes(record, traits):
        slots = form.TRAIT_SLOTS
        if record is None:
            raise EditError("This player has no traits in the roster to change.")
        top = (1 << record._fmap[slots[0]].bit_count) - 1
        if not isinstance(traits, list) or any(type(t) is not int or not 0 < t <= top for t in traits):
            raise EditError(f"A trait has to be a number from 1 to {top}.")
        if len(set(traits)) < len(traits):
            raise EditError("A player can't have the same trait twice.")
        if len(traits) > len(slots):
            raise EditError(f"A player can have {len(slots)} traits at most.")
        # The game's own rosters fill the slots from the first, lowest trait first.
        filled = sorted(traits) + [0] * (len(slots) - len(traits))
        return list(zip([record] * len(slots), slots, filled))

    def _roster_rows(self, pid):
        lookup = self._index_to_player()
        return [r for r in self._records(f.ROSTERS) if lookup.get(r.get_int("XSWT")) == pid]

    def indexes(self):
        """{player: their number in Player Index}, which the rosters and free agents use."""
        return {player: index for index, player in self._index_to_player().items()}

    def places(self):
        """{(player, team): their row in Rosters And Lines}"""
        lookup = self._index_to_player()
        return {(lookup.get(r.get_int("XSWT")), r.get_int("dXSB")): r for r in self._records(f.ROSTERS)}

    def is_free(self, pid):
        return pid in self._free_agents

    def style_of(self, pid):
        skill = self._record(pid, form.AI[self.is_goalie(pid)])
        return skill.get_int("QgFs") if skill else None

    def _match_styles(self):
        """Corrects team rows with another style than their player has, which is what the game's menus would show.
        Older versions of this editor, and other tools, left them behind."""
        lookup = self._index_to_player()
        for row in self._records(f.ROSTERS):
            pid = lookup.get(row.get_int("XSWT"))
            style = self.style_of(pid) if pid in self._bios and "QgFs" in row._fmap else None
            if style is not None and row.get_int("QgFs") != style:
                row.set("QgFs", str(style))
                self.db.dirty = True

    def moved(self, pids):
        """Brings the lists up to date after players changed teams."""
        lookup = self._index_to_player()
        self._free_agents = {lookup.get(r.get_int("XSWT")) for r in self._records(f.FREE_AGENTS)}
        self.players = [self._player(p["id"]) if p["id"] in pids else p for p in self.players]
        self.memberships = self._read_memberships()

    def renewed_arenas(self):
        """Brings the list up to date after an arena was edited."""
        self.arenas = self._read_arenas()

    def renewed_teams(self):
        """Brings the lists up to date after a team was edited."""
        self.leagues, self.teams = self._read_teams()

    # ── Numbers and captains ───────────────────────────────────────────────

    def set_member(self, team, pid, changes):
        """Changes a player's "number" on a team, or their "captaincy": "C", "A" or None. A team has one captain, so
        the old one gets what the new one had."""
        self.find(pid)
        rows = [r for r in self._roster_rows(pid) if r.get_int("dXSB") == team]
        if not rows:
            raise EditError("That player isn't on that team.")
        codes = {None: 0, **{letter: code for code, letter in f.CAPTAINCY.items()}}
        if not changes or not set(changes) <= {"number", "captaincy"}:
            raise EditError("Bad request.")
        if "captaincy" in changes and changes["captaincy"] not in codes:
            raise EditError("A player can be a captain, an alternate or neither.")
        if "number" in changes:
            self.edit(pid, {f"jersey:{team}": changes["number"]})
        if "captaincy" in changes:
            letter, before = codes[changes["captaincy"]], rows[0].get_int("mCcl")
            if letter == codes["C"]:
                for r in self._records(f.ROSTERS):
                    if r.get_int("dXSB") == team and r.get_int("mCcl") == letter:
                        r.set("mCcl", str(before))
            rows[0].set("mCcl", str(letter))
            self.db.dirty = True
            self.memberships = self._read_memberships()
        return {"members": [m for m in self.memberships if m["team"] == team], "player": self._player(pid)}

    # ── Lines ──────────────────────────────────────────────────────────────

    def _line_codes(self):
        return {field.name for field in self.db.get_table(f.ROSTERS).fields}

    def _lines(self, team):
        if team not in self._team_ids:
            raise EditError("That team isn't in this roster.")
        lookup, players = self._index_to_player(), {p["id"]: p for p in self.players}
        rows = [(r, players[pid]) for r in self._records(f.ROSTERS)
                if r.get_int("dXSB") == team and (pid := lookup.get(r.get_int("XSWT"))) in players]
        return lines.Lines(rows, self._line_codes())

    def _store_lines(self, team_lines):
        if team_lines.store():
            self.db.dirty = True
        return team_lines.describe()

    def lines(self, team):
        """Who is in each spot of a team's lines, and who is dressed."""
        return self._lines(team).describe()

    def set_lines(self, team, spots=None, dressed=None):
        """Changes some spots, {code: player or None}, and who is dressed, {player: bool}."""
        team_lines = self._lines(team)
        for pid, on in (dressed or {}).items():
            team_lines.dress(int(pid), bool(on))
        team_lines.put(spots or {})
        return self._store_lines(team_lines)

    def fill_lines(self, team, start_over=False):
        """Fills the empty spots with the best players that fit. `start_over` makes all the lines again."""
        team_lines = self._lines(team)
        team_lines.fill(start_over)
        return self._store_lines(team_lines)

    def _refresh(self, pid):
        """Brings the lists up to date after an edit."""
        self.players = [self._player(pid) if p["id"] == pid else p for p in self.players]
        self.memberships = self._read_memberships()

    def copy(self, source, targets, keys):
        """Copies some of a player's values, single ones or whole GROUPS, to others of the same kind."""
        self.find(source)
        goalie = self.is_goalie(source)
        groups = form.GROUPS[goalie]
        allowed = set(form.EQUIPMENT[goalie]) | form.COPIED_ALONE | set(groups)
        if not keys or not set(keys) <= allowed:
            raise EditError("Choose what to copy.")
        for pid in targets:
            self.find(pid)
            if self.is_goalie(pid) != goalie:
                raise EditError("Skaters and goalies can't be copied to each other.")
        targets = [pid for pid in targets if pid != source]
        if "style" in keys and "bio" not in keys and not goalie and any(
                self._is_defenseman(pid) != self._is_defenseman(source) for pid in targets):
            raise EditError("Forwards and defensemen have different player styles. Untick Player Style to copy the rest.")
        have, wanted = self.player(source)["values"], {}
        for key in keys:
            names = groups.get(key, [key])
            found = {name: value for name, value in have.items()
                     if name in names or (name.startswith("color:") and "colors" in names)}
            if not found:
                raise EditError(f"The player you're copying from has no {key} in the roster.")
            wanted.update(found)
        if wanted.get("born", "") is None:
            del wanted["born"]  # not a real date
        # Work out every change first, so a refused one leaves everybody as they were.
        writes = [write for pid in targets for key, value in wanted.items()
                  for write in self._writes(pid, goalie, key, value)]
        for record, code, value in writes:
            record.set(code, str(value))
        self.db.dirty = self.db.dirty or bool(writes)
        self.players = [self._player(p["id"]) if p["id"] in targets else p for p in self.players]
        self.memberships = self._read_memberships()
        return len(targets)

    def _is_defenseman(self, pid):
        return f.POSITIONS.get(self._bios[pid].get_int("vjla")) == "D"
