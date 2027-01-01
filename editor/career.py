"""Career statistics, which the game keeps in nhlng.db rather than in the roster."""

from . import fields as f
from .dbfile import MAX_RECORDS
from .player_form import EditError

PHASES = ("season", "playoffs")
LEAGUES = {"NHL": 0, "AHL": 1}
TABLES = {(False, "season"): "tsSy", (False, "playoffs"): "OAqO",
          (True, "season"): "USfF", (True, "playoffs"): "nCDp"}

PLAYER, YEAR, LEAGUE, TEAMS = "wBIz", "qFnd", "xMjj", "lyxL"
PLUS_MINUS = "Uomt"
# Plus/minus is stored with this added, so it can go below zero.
PLUS_MINUS_ZERO = {"season": 64, "playoffs": 32}

# (key, stored code, heading, what it means)
SKATER = [
    ("gp", "VTsq", "GP", "Games played"), ("g", "MERA", "G", "Goals"), ("a", "xEsZ", "A", "Assists"),
    ("pts", "Yyym", "PTS", "Points"), ("pm", PLUS_MINUS, "+/-", "Plus/minus"),
    ("pim", "oUlY", "PIM", "Penalty minutes"), ("sog", "oSVQ", "S", "Shots"),
    ("ppg", "mKrS", "PPG", "Power play goals"), ("shg", "pDcw", "SHG", "Shorthanded goals"),
    ("gwg", "pwAd", "GWG", "Game-winning goals"),
]
GOALIE = [
    ("gp", "VTsq", "GP", "Games played"), ("w", "zjtP", "W", "Wins"), ("l", "cxMK", "L", "Losses"),
    ("t", "quTy", "T", "Ties"), ("so", "COdM", "SO", "Shutouts"), ("ga", "ZgMz", "GA", "Goals against"),
    ("sa", "uIbN", "SA", "Shots against"), ("svp", "ZMAR", "SV%", "Save percentage"),
    ("gaa", "beSh", "GAA", "Goals-against average"), ("min", "codR", "MIN", "Minutes"),
    ("g", "MERA", "G", "Goals"), ("a", "xEsZ", "A", "Assists"), ("pts", "Yyym", "PTS", "Points"),
    ("pim", "oUlY", "PIM", "Penalty minutes"),
]
# Stored as whole numbers: .915 is 915 and 2.57 is 257.
SCALE = {"svp": 1000, "gaa": 100}


def season_name(year):
    return f"{year - 1}-{year % 100:02d}"


def with_totals(row, goalie):
    """Fills in the columns that follow from the others."""
    row = dict(row)
    row["pts"] = (row.get("g") or 0) + (row.get("a") or 0)
    if goalie:
        if row.get("sa"):
            row["svp"] = round(1 - (row.get("ga") or 0) / row["sa"], 3)
        if row.get("min"):
            row["gaa"] = round((row.get("ga") or 0) * 60 / row["min"], 2)
    return row


class Career:
    """The stats tables of an open nhlng.db."""

    def __init__(self, db):
        self.db = db
        self.tables = {key: db.get_table(name) for key, name in TABLES.items()}

    @staticmethod
    def has_stats(db):
        return all(db.get_table(name) for name in TABLES.values())

    def _columns(self, goalie, phase):
        bits = {x.name: x.bit_count for x in self.tables[goalie, phase].fields}
        return [(key, code, head, title, bits[code]) for key, code, head, title in
                (GOALIE if goalie else SKATER) if code in bits]

    def _limits(self, phase, key, code, bits):
        zero = PLUS_MINUS_ZERO[phase] if code == PLUS_MINUS else 0
        scale = SCALE.get(key, 1)
        low, high = -zero, (1 << bits) - 1 - zero
        if key == "svp":
            high = min(high, 1000)
        return low / scale if scale > 1 else low, high / scale if scale > 1 else high

    def columns(self, goalie):
        found = {}
        for phase in PHASES:
            found[phase] = []
            for key, code, head, title, bits in self._columns(goalie, phase):
                low, high = self._limits(phase, key, code, bits)
                found[phase].append({"key": key, "label": head, "title": title, "min": low, "max": high})
        return found

    def _mine(self, goalie, phase, pid):
        # These tables count players from 1, one more than the ID used everywhere else.
        return [r for r in self.tables[goalie, phase].records if r.get_int(PLAYER) == pid + 1]

    def rows(self, pid, goalie):
        """A player's rows in both phases, newest first. `row` says which stored row each one is."""
        found = {}
        for phase in PHASES:
            rows = []
            for i, record in enumerate(self._mine(goalie, phase, pid)):
                row = {"row": i, "year": record.get_int(YEAR) + f.YEAR_OFFSET,
                       "league": "AHL" if record.get_int(LEAGUE) else "NHL", "team": record.get(TEAMS).strip().strip("-")}
                for key, code, *_ in self._columns(goalie, phase):
                    value = record.get_int(code)
                    if code == PLUS_MINUS:
                        value -= PLUS_MINUS_ZERO[phase]
                    row[key] = value / SCALE[key] if key in SCALE else value
                rows.append(row)
            rows.sort(key=lambda r: (-r["year"], r["league"] != "NHL"))
            found[phase] = rows
        return found

    def _fill(self, record, pid, goalie, phase, row):
        year, league, team = row.get("year"), row.get("league"), row.get("team") or ""
        if type(year) is not int or not f.YEAR_OFFSET < year <= f.YEAR_OFFSET + 255:
            raise EditError("Every season needs a year, such as 2014-15.")
        where = season_name(year)
        if league not in LEAGUES:
            raise EditError(f"The game only keeps NHL and AHL seasons, so {where} has to be one of those.")
        if not isinstance(team, str) or len(team.encode("utf-8")) > 11:
            raise EditError(f"The team for {where} is too long. The game has room for 11 letters, such as WSH-NYR.")
        values = {PLAYER: pid + 1, YEAR: year - f.YEAR_OFFSET, LEAGUE: LEAGUES[league], TEAMS: team.strip().strip("-") or "-"}
        for key, code, head, title, bits in self._columns(goalie, phase):
            low, high = self._limits(phase, key, code, bits)
            value = row.get(key) or 0
            whole = isinstance(value, int) or (key in SCALE and isinstance(value, float))
            if isinstance(value, bool) or not whole or not low <= value <= high:
                raise EditError(f"{title} for {where} has to be from {low:g} to {high:g}.")
            values[code] = (round(value * SCALE[key]) if key in SCALE
                            else value + (PLUS_MINUS_ZERO[phase] if code == PLUS_MINUS else 0))
        for code, value in values.items():
            record.set(code, str(value))

    def set_rows(self, pid, goalie, changes):
        """Replaces a player's rows in the phases given. Rows that came from the file keep
        the columns the page doesn't show."""
        if not isinstance(changes, dict) or not set(changes) <= set(PHASES):
            raise EditError("Bad request.")
        ready = {}
        for phase, rows in changes.items():
            table = self.tables[goalie, phase]
            stored = self._mine(goalie, phase, pid)
            records = []
            for row in rows:
                record = self.db.new_record(table)
                source = row.get("row")
                if type(source) is int and 0 <= source < len(stored):
                    record.raw[:] = stored[source].raw
                self._fill(record, pid, goalie, phase, row)
                records.append(record)
            records.sort(key=lambda r: (r.get_int(YEAR), r.get_int(LEAGUE)))
            ready[phase] = records
        for phase, records in ready.items():
            self._put(self.tables[goalie, phase], pid, records)

    def copy(self, source, targets, goalie):
        """Replaces the careers of other players with this one's."""
        for phase in PHASES:
            table, mine = self.tables[goalie, phase], self._mine(goalie, phase, source)
            for pid in targets:
                records = []
                for record in mine:
                    copied = self.db.new_record(table)
                    copied.raw[:] = record.raw
                    copied.set(PLAYER, str(pid + 1))
                    records.append(copied)
                self._put(table, pid, records)

    def _put(self, table, pid, records):
        """The game's own file is in player order, so keep a player's rows where they belong."""
        ids = [r.get_int(PLAYER) for r in table.records]
        if pid + 1 in ids:
            at = ids.index(pid + 1)
        else:
            at = next((i for i, other in enumerate(ids) if other > pid + 1), len(ids))
            if ids != sorted(ids):
                at = len(ids)
        before = [r for r in table.records[:at]]
        after = [r for r in table.records[at:] if r.get_int(PLAYER) != pid + 1]
        self.db.replace_records(table, before + records + after)

    def set_careers(self, careers):
        """Replaces the whole career of many players at once: {(player ID, goalie): {phase: rows}}."""
        ready = {}
        for (role, phase), table in self.tables.items():
            new = []
            for (pid, goalie), phases in careers.items():
                if goalie == role:
                    for row in phases[phase]:
                        record = self.db.new_record(table)
                        self._fill(record, pid, goalie, phase, row)
                        new.append(record)
            replaced = {pid + 1 for pid, goalie in careers if goalie == role}
            kept = [r for r in table.records if r.get_int(PLAYER) not in replaced]
            if len(kept) + len(new) > MAX_RECORDS:
                raise EditError(f"That's {len(kept) + len(new):,} seasons, and the file can only hold {MAX_RECORDS:,}. "
                                "Choose fewer teams.")
            ready[role, phase] = sorted(kept + new, key=lambda r: (r.get_int(PLAYER), r.get_int(YEAR), r.get_int(LEAGUE)))
        for key, records in ready.items():
            if any(goalie == key[0] for _, goalie in careers):
                self.db.replace_records(self.tables[key], records)

    def _codes(self, goalie, phase):
        return [YEAR, LEAGUE, TEAMS] + [code for _, code, *_ in self._columns(goalie, phase)]

    def _content(self, record, codes):
        return tuple(record.get(code).strip() if code == TEAMS else record.get_int(code) for code in codes)

    def everyone(self):
        """What is stored for each player: {(goalie, phase): {player ID: seasons}}, to compare with stored_form."""
        found = {}
        for (goalie, phase), table in self.tables.items():
            codes, players = self._codes(goalie, phase), {}
            for record in table.records:
                players.setdefault(record.get_int(PLAYER) - 1, []).append(self._content(record, codes))
            found[goalie, phase] = {pid: sorted(rows) for pid, rows in players.items()}
        return found

    def stored_form(self, rows, goalie, phase):
        """The same for rows that aren't stored yet."""
        codes, found = self._codes(goalie, phase), []
        for row in self.fit(rows, goalie, phase)[0]:
            record = self.db.new_record(self.tables[goalie, phase])
            self._fill(record, 0, goalie, phase, row)
            found.append(self._content(record, codes))
        return sorted(found)

    def names(self):
        """Everyone's name by ID, as this file has them."""
        bios = self.db.get_table(f.BIOS)
        return {r.get_int("wBIz"): f"{r.get('HdeP')} {r.get('QbMR')}".strip() for r in bios.records} if bios else {}

    def name_of(self, pid):
        """The player this file has under an ID, to spot a file that doesn't go with the roster.
        Blank for an unused created-player slot, and None if it doesn't have the ID."""
        bios = self.db.get_table(f.BIOS)
        for record in bios.records if bios else []:
            if record.get_int("wBIz") == pid:
                return f"{record.get('HdeP')} {record.get('QbMR')}".strip()
        return None

    def fit(self, rows, goalie, phase):
        """Trims imported rows to what the game can store. Returns the rows and what was trimmed."""
        notes, fitted = [], []
        for row in rows:
            row = dict(row)
            for key, code, _, title, bits in self._columns(goalie, phase):
                low, high = self._limits(phase, key, code, bits)
                value = row.get(key) or 0
                if not low <= value <= high:
                    row[key] = min(max(value, low), high)
                    notes.append(f"{season_name(row['year'])} {title.lower()}: {value} saved as {row[key]:g}, "
                                 "the game's limit")
            fitted.append(row)
        return fitted, notes
