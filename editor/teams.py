"""Edits what a team is: its data, its list of jerseys and the colors of its gloves and helmets.

How the tables fit together, from the game's own roster:
- Team Jerseys has a row for each jersey. The cut, art number and variant are the numbers in the names of its files.
- Stock Team Equipment stores Teams.vfEq + 1, and also the other numbers in it one higher, so that 0 is "any". Its
  variant is the variant of the jersey the colors go with, + 1, and 0 is for every jersey that has no colors of its
  own. Its era is the cut of the jersey + 1, and its brand the number of the one glove or helmet it's for, + 1.
- That table is always full. Rows without a team, equipment 0, are the spare ones.
"""

from collections import Counter

from . import fields as f
from .player_form import Choice, EditError, Flag, Number, Text
from .strategies import Strategies

NO_TEAM = 255  # what spare equipment rows have for a team
ALTERNATE = 2  # in fields.JERSEY_CALLED
MOST_JERSEYS = 32  # the order is five bits

FIELDS = {
    "name": Text(f.TEAMS, "YmkJ", "Team Name"),
    "city": Text(f.TEAMS, "QNTI", "City"),
    "abbr": Text(f.TEAMS, "xsnn", "Abbreviation"),
    "arena": Choice(f.TEAMS, "buDa", "Arena", {}),
    "league": Choice(f.TEAMS, "xMjj", "League", {}),
    "group": Choice(f.TEAMS, "iIBl", "League Group", {}),
    "conference": Choice(f.TEAMS, "OwTu", "Conference", {}),
    "division": Choice(f.TEAMS, "CGMK", "Division", {}),
    "rival1": Choice(f.TEAMS, "erSL", "Rival 1", {}),
    "rival2": Choice(f.TEAMS, "SqVn", "Rival 2", {}),
    "affiliate": Choice(f.TEAMS, "CsxT", "AHL Affiliate", {}),
    "active": Flag(f.TEAMS, "kKYN", "Active"),
    "art": Number(f.TEAMS, "lOnr", "Art ID", 0, 32767),
    "artAbbr": Text(f.TEAMS, "rbPR", "Art Abbreviation"),
    "audio": Number(f.TEAMS, "oazN", "Audio ID", 0, 2047),
    "audio2": Number(f.TEAMS, "MSly", "Audio ID 2", 0, 4095),
    "coach": Number(f.TEAMS, "ATUU", "Coach Head", 0, 65535),
    "tunnel": Number(f.TEAMS, "StZX", "Tunnel", 0, 255),
    "spotlight": Number(f.TEAMS, "TTmQ", "Spotlight", 0, 255),
    **{f"mask:{style}:{who}": Number(f.TEAMS, code, f"{f.MASK_STYLES[style]} {who}", 0, 511)
       for style, codes in f.TEAM_MASKS.items() for who, code in zip(("starter", "backup"), codes)},
}
COLORS = {"color:0": ("ZXmA", "Mqej", "EUWQ"), "color:1": ("XLfd", "iCHm", "qEvF")}
OTHER_TEAMS = ("rival1", "rival2", "affiliate")  # these store Teams.vfEq + 1, with 0 for none

# The conferences and divisions of the original NHL. The others only have numbers.
CONFERENCES = {1: "Western", 2: "Eastern"}
DIVISIONS = {3: "Pacific", 4: "Central", 5: "Atlantic", 6: "Metropolitan"}

JERSEY_FIELDS = {
    "cut": Choice(f.JERSEYS, "cVLR", "Cut", f.JERSEY_CUTS),
    "art": Number(f.JERSEYS, "GDQL", "Art ID", 0, 32767),
    "variant": Number(f.JERSEYS, "FccT", "Variant", 0, 31),
    "called": Choice(f.JERSEYS, "UuZg", "Name", f.JERSEY_CALLED),
    "light": Flag(f.JERSEYS, "Ughr", "Light color"),
    "default": Flag(f.JERSEYS, "yFSM", "Default"),
    "helmetLogo": Flag(f.JERSEYS, "JpWa", "Helmet logo"),
    "helmetNumbers": Flag(f.JERSEYS, "aEfN", "Helmet numbers"),
    "laces": Flag(f.JERSEYS, "tWcJ", "Laces"),
    "locked": Flag(f.JERSEYS, "vInP", "Locked"),
}


def color(value):
    """The three levels of "#rrggbb"."""
    try:
        rgb = bytes.fromhex(value.removeprefix("#"))
    except (AttributeError, TypeError, ValueError):
        rgb = b""
    if len(rgb) != 3:
        raise EditError("That isn't a color.")
    return rgb


def hex_color(record, codes):
    return "#" + "".join(f"{record.get_int(code) or 0:02x}" for code in codes)


class Teams:
    def __init__(self, roster):
        self.roster = roster
        self.db = roster.db
        self.strategies = Strategies(roster.db)

    def _table(self, name, what):
        table = self.db.get_table(name)
        if table is None:
            raise EditError(f"This roster has no {what}.")
        return table

    def _records(self, name):
        table = self.db.get_table(name)
        return table.records if table else []

    def _team(self, team):
        for r in self._records(f.TEAMS):
            if r.get_int("vfEq") == team:
                return r
        raise EditError("That team isn't in this roster.")

    def _bits(self, table):
        found = self.db.get_table(table)
        return {x.name: x.bit_count for x in found.fields} if found else {}

    # ── Team data ──────────────────────────────────────────────────────────

    def schema(self, league_names=None):
        """The fields this file has, and what each may be."""
        bits, about = self._bits(f.TEAMS), {}
        for key, field in FIELDS.items():
            if field.code in bits:
                about[key] = {"key": key, **field.describe(bits[field.code])}
                if about[key]["kind"] == "choice":
                    about[key]["options"] = self._options(key, bits[field.code], league_names or {})
        jersey_bits = self._bits(f.JERSEYS)
        return {"fields": about, "maskStyles": {style: f.MASK_STYLES[style] for style in f.TEAM_MASKS},
                "jersey": {key: field.describe(jersey_bits[field.code]) for key, field in JERSEY_FIELDS.items()
                           if field.code in jersey_bits},
                "strategy": self.strategies.schema()}

    def _options(self, key, bits, league_names):
        top = (1 << bits) - 1
        def options(names):
            return [{"value": value, "label": label} for value, label in names if value <= top]
        by_name = sorted(self.roster.teams, key=lambda t: t["name"].casefold())
        if key == "arena":
            return options(sorted(((a["id"], f"{a['name']} (#{a['id']})") for a in self.roster.arenas),
                                  key=lambda o: o[1].casefold()))
        if key in OTHER_TEAMS:
            return options([(0, "None"), *((t["id"] + 1, t["name"]) for t in by_name)])
        if key == "league":
            used = {r.get_int("xMjj") or 0 for r in self._records(f.TEAMS)}
            named = [(n, league_names.get(group) or f.LEAGUES[group][1]) for n, group in enumerate(f.GAME_LEAGUES)]
            named += [(n, name) for n, (_, name) in f.MORE_GAME_LEAGUES.items()]
            added = [(n, f"Added league {n}") for n in sorted(used) if n >= f.FIRST_ADDED_LEAGUE]
            return options((n, f"{n}: {name}") for n, name in [*named, *added, (f.NO_LEAGUE, "None")])
        if key == "group":
            return options((n, name) for n, (_, name) in f.LEAGUES.items())
        code, known = FIELDS[key].code, CONFERENCES if key == "conference" else DIVISIONS
        members = {}
        for r in self._records(f.TEAMS):
            members.setdefault(r.get_int(code), []).append(r.get("YmkJ").strip() or "Unnamed team")
        def label(n):
            some = members.get(n, [])
            hint = f"{some[0]} and {len(some) - 1} more" if len(some) > 1 else some[0] if some else "no teams"
            return f"{n}: {known[n]}" if n in known else f"{n} ({hint})"
        return options((n, label(n)) for n in sorted({*members, *known}))

    def sharing_art(self, art):
        """The teams with an art abbreviation, which also share their names in the game's menus."""
        same = {r.get_int("vfEq") for r in self._records(f.TEAMS) if (r.get("rbPR") or "").strip().lower() == art.lower()}
        return [t for t in self.roster.teams if t["id"] in same]

    def data(self, team):
        r, bits = self._team(team), self._bits(f.TEAMS)
        values = {key: r.get(field.code).strip() if isinstance(field, Text) else field.show(r.get_int(field.code))
                  for key, field in FIELDS.items() if field.code in bits}
        values.update({key: hex_color(r, codes) for key, codes in COLORS.items()})
        return values

    def edit(self, team, changes):
        """Changes some of a team's data. If any of it is refused, nothing is changed."""
        r, bits, writes = self._team(team), self._bits(f.TEAMS), []
        if not isinstance(changes, dict):
            raise EditError("Bad request.")
        for key, value in changes.items():
            if key in COLORS:
                writes += zip(COLORS[key], color(value))
                continue
            field = FIELDS.get(key)
            if not field or field.code not in bits:
                raise EditError(f"{key} can't be changed for this team.")
            stored = field.store(value, bits[field.code])
            if key == "name" and not stored:
                raise EditError("A team needs a name.")
            if key in OTHER_TEAMS and stored and not any(t["id"] == stored - 1 for t in self.roster.teams):
                raise EditError("That team isn't in this roster.")
            if key == "arena" and not any(a["id"] == stored for a in self.roster.arenas):
                raise EditError("That arena isn't in this roster.")
            writes.append((field.code, stored))
        self._write(r, writes)
        if writes:
            self.roster.renewed_teams()
        return self.data(team)

    def _write(self, record, writes):
        for code, value in writes:
            record.set(code, value if isinstance(value, str) else str(value))
        self.db.dirty = self.db.dirty or bool(writes)

    # ── Jerseys ────────────────────────────────────────────────────────────

    def _storage(self):
        """The custom team that holds jerseys no team uses, which is how some mods keep them. A custom team can't have
        jerseys in the game, so one with jerseys of several teams is that."""
        custom = {r.get_int("vfEq") for r in self._records(f.TEAMS) if r.get_int("RREB") == 1}
        art = {}
        for r in self._records(f.JERSEYS):
            if r.get_int("mCXg") in custom:
                art.setdefault(r.get_int("mCXg"), set()).add(r.get_int("GDQL"))
        return max((t for t in art if len(art[t]) > 1), key=lambda t: len(art[t]), default=None)

    def _own_jerseys(self, team):
        """[(row, record)] in the game's order."""
        rows = [(i, r) for i, r in enumerate(self._records(f.JERSEYS)) if r.get_int("mCXg") == team]
        return sorted(rows, key=lambda pair: pair[1].get_int("tYnx"))

    def _jersey(self, team, row):
        records = self._table(f.JERSEYS, "jerseys").records
        if not 0 <= row < len(records) or records[row].get_int("mCXg") != team:
            raise EditError("That jersey isn't on this team any more.")
        return records[row]

    @staticmethod
    def _about(row, r):
        return {"row": row, **{key: field.show(r.get_int(field.code)) for key, field in JERSEY_FIELDS.items()
                               if r.get_int(field.code) is not None}}

    def jerseys(self, team):
        return [self._about(row, r) for row, r in self._own_jerseys(team)]

    def edit_jersey(self, team, row, changes):
        r, bits, writes = self._jersey(team, row), self._bits(f.JERSEYS), []
        for key, value in dict(changes).items():
            field = JERSEY_FIELDS.get(key)
            if not field or field.code not in bits:
                raise EditError(f"{key} can't be changed for this jersey.")
            stored = field.store(value, bits[field.code])
            writes.append((field.code, stored))
            if key == "variant":
                writes.append(("ddOX", stored))  # the same number, for the picture in the menus
        self._write(r, writes)

    def add_jersey(self, team, cut, art, variant):
        """Puts a jersey at the end of a team's list. One that is in storage moves out of it."""
        self._team(team)
        table = self._table(f.JERSEYS, "jerseys")
        bits = self._bits(f.JERSEYS)
        writes = [(field.code, field.store(value, bits[field.code])) for field, value in (
            (JERSEY_FIELDS["cut"], cut), (JERSEY_FIELDS["art"], art), (JERSEY_FIELDS["variant"], variant))]
        have, storage = self._own_jerseys(team), self._storage()
        def same(r):
            return all(r.get_int(code) == value for code, value in writes)
        if any(same(r) for _, r in have):
            raise EditError("This team has that jersey already.")
        if len(have) >= MOST_JERSEYS:
            raise EditError(f"A team can have {MOST_JERSEYS} jerseys at most.")
        spare = None if storage in (None, team) else next((r for _, r in self._own_jerseys(storage) if same(r)), None)
        if spare is None:
            if len(table.records) >= table.max_records:
                raise EditError(f"The roster has room for {table.max_records} jerseys, and it's full. "
                                "Remove one from another team first.")
            spare = self.db.new_record(table)
            kin = next((r for _, r in have if r.get_int("cVLR") == cut), have[0][1] if have else None)
            writes += [("ddOX", variant), ("UuZg", ALTERNATE if have else f.HOME_JERSEY)]
            if kin:
                writes += [(code, kin.get_int(code)) for code in ("JpWa", "aEfN")]
            self.db.replace_records(table, [*table.records, spare])
        last = max((r.get_int("tYnx") for _, r in have), default=-1)
        # A locked jersey asks for a code in the game.
        self._write(spare, [*writes, ("mCXg", team), ("tYnx", last + 1), ("yFSM", 0), ("vInP", 0)])
        self._number(team)

    def remove_jersey(self, team, row):
        """Takes a jersey off a team: into storage if the roster has one, or else out of the file."""
        r, storage = self._jersey(team, row), self._storage()
        if len(self._own_jerseys(team)) == 1:
            raise EditError("A team needs at least one jersey.")
        if storage is None or storage == team:
            table = self.db.get_table(f.JERSEYS)
            self.db.replace_records(table, [other for other in table.records if other is not r])
        else:
            self._write(r, [("mCXg", storage), ("yFSM", 0)])
        if storage != team:
            self._number(team)

    def move_jersey(self, team, row, step):
        rows = [r for _, r in self._own_jerseys(team)]
        at = rows.index(self._jersey(team, row))
        to = at + (1 if step > 0 else -1)
        if 0 <= to < len(rows):
            rows[at], rows[to] = rows[to], rows[at]
            self._number(team, rows)

    def _number(self, team, rows=None):
        """The game's own lists count from 0 without gaps."""
        for i, r in enumerate(rows or [r for _, r in self._own_jerseys(team)]):
            if r.get_int("tYnx") != i:
                self._write(r, [("tYnx", i)])

    def jersey_owners(self):
        """{"cut_art_variant": teams that have it}, with the storage left out, and every jersey by the name it has."""
        storage, owners, called = self._storage(), {}, {}
        for r in self._records(f.JERSEYS):
            key = "_".join(str(r.get_int(code)) for code in ("cVLR", "GDQL", "FccT"))
            called.setdefault(key, r.get_int("UuZg"))
            if r.get_int("mCXg") != storage:
                owners.setdefault(key, []).append(r.get_int("mCXg"))
        return {"owners": owners, "called": called}

    # ── Glove and helmet colors ────────────────────────────────────────────

    def _gear_rows(self, team, kind):
        number = f.TEAM_GEAR_KINDS[kind]
        return [(i, r) for i, r in enumerate(self._records(f.TEAM_GEAR))
                if r.get_int("dXSB") == team + 1 and r.get_int("jJpM") == number]

    @staticmethod
    def _best(rows, jersey=None):
        """The row for a jersey, or without one the team's default."""
        variant, era = (jersey["variant"] + 1, jersey["cut"] + 1) if jersey else (0, 0)
        def rank(pair):
            r = pair[1]
            return r.get_int("FccT") != variant, r.get_int("VhbR") != era, pair[0]
        fits = [(i, r) for i, r in rows if r.get_int("TKWL") == 0 and r.get_int("FccT") in (0, variant)
                and (not jersey or r.get_int("VhbR") in (0, era))]
        return min(fits, key=rank, default=None)

    def gear(self, team):
        """{kind: {"sets", "default", "jerseys"}}. Each jersey has the row of the colors that go with it."""
        jerseys, found = self.jerseys(team), {}
        for kind in f.TEAM_GEAR_KINDS:
            rows = self._gear_rows(team, kind)
            default = self._best(rows)
            matched = {}
            for jersey in jerseys:
                best = self._best(rows, jersey)
                matched[jersey["row"]] = best[0] if best else None
            found[kind] = {
                "sets": [{
                    "row": i,
                    "variant": r.get_int("FccT") - 1 if r.get_int("FccT") else None,
                    "cut": r.get_int("VhbR") - 1 if r.get_int("VhbR") else None,
                    "only": r.get_int("TKWL") - 1 if r.get_int("TKWL") else None,
                    "colors": [hex_color(r, codes) for codes in f.TEAM_GEAR_COLORS],
                } for i, r in rows],
                "default": default and default[0],
                "jerseys": matched,
            }
        return found

    def _gear_row(self, team, kind, row):
        found = dict(self._gear_rows(team, kind)).get(row) if kind in f.TEAM_GEAR_KINDS else None
        if found is None:
            raise EditError("Those colors aren't in the roster any more.")
        return found

    def color_gear(self, team, kind, row, colors):
        """Changes zones of one set of colors: {zone: "#rrggbb"}"""
        r, writes = self._gear_row(team, kind, row), []
        for zone, value in colors.items():
            if not str(zone).isdecimal() or int(zone) >= len(f.TEAM_GEAR_COLORS):
                raise EditError("That color can't be changed.")
            writes += zip(f.TEAM_GEAR_COLORS[int(zone)], color(value))
        self._write(r, writes)

    def add_gear(self, team, kind, jersey=None):
        """Gives a jersey, by its row, colors of its own, or the team its default. They start as a copy of what it had."""
        self._team(team)
        if kind not in f.TEAM_GEAR_KINDS:
            raise EditError("Bad request.")
        table, rows = self._table(f.TEAM_GEAR, "team equipment colors"), self._gear_rows(team, kind)
        about = self._about(jersey, self._jersey(team, jersey)) if jersey is not None else None
        now = self._best(rows, about)
        variant = about["variant"] + 1 if about else 0
        if now and now[1].get_int("FccT") == variant:
            raise EditError("It has colors of its own already.")
        now = now or next(iter(rows), None)
        if spare := next((r for r in table.records if r.get_int("jJpM") == 0), None):
            pass
        elif len(table.records) < table.max_records:
            spare = self.db.new_record(table)
            spare.set("vfEq", str(max((r.get_int("vfEq") or 0 for r in table.records), default=-1) + 1))
            self.db.replace_records(table, [*table.records, spare])
        else:
            raise EditError("The roster has no room for more equipment colors.")
        if now:
            levels = [(code, now[1].get_int(code)) for codes in f.TEAM_GEAR_COLORS for code in codes]
        else:
            data = self.data(team)
            levels = [pair for i, codes in enumerate(f.TEAM_GEAR_COLORS)
                      for pair in zip(codes, color(data["color:1" if i % 3 == 2 else "color:0"]))]
        self._write(spare, [("dXSB", team + 1), ("jJpM", f.TEAM_GEAR_KINDS[kind]), ("TKWL", 0), ("VhbR", 0),
                            ("FccT", variant), *levels])

    def remove_gear(self, team, kind, rows):
        """Takes sets of colors away, so that the default is used instead."""
        found = [self._gear_row(team, kind, row) for row in rows]
        default = self._best(self._gear_rows(team, kind))
        if default and default[0] in rows:
            raise EditError("A team needs its default colors.")
        for r in found:
            self._write(r, [(x.name, 0) for x in r.fields if x.name != "vfEq"] + [("dXSB", NO_TEAM)])

    # ── What the page gets ─────────────────────────────────────────────────

    def worn(self, team):
        """The glove and helmet most players of a team wear, for the preview."""
        on_team, found = {m["player"] for m in self.roster.memberships if m["team"] == team}, {}
        for kind, code in (("gloves", "NmUR"), ("helmet", "YUZp")):
            count = Counter(r.get_int(code) for r in self._records(f.SKATER_GEAR) if r.get_int("wBIz") in on_team)
            count.pop(None, None)
            if count:
                found[kind] = count.most_common(1)[0][0]
        return found

    def page(self, team):
        return {"values": self.data(team), "jerseys": self.jerseys(team), "gear": self.gear(team),
                "worn": self.worn(team), "strategy": self.strategies.data(team),
                "isStorage": self._storage() == team, "hasStorage": self._storage() is not None}
