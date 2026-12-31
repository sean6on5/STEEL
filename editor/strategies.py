"""A team's strategies: how it forechecks, defends and plays special teams, and the dials of its lines and pairs.

The dials are the game's own "biases". Its language file names them TXT_FORWARD_BIAS1 to 5 and TXT_DEFENSE_BIAS1 and 2,
and the roster XML gives the fields. The biases without a text there are 5 for every team, or have no known meaning
(YPGK, the second one of the team), so they're left as they are.
"""

from . import fields as f
from .player_form import Choice, EditError, Number


class Option(Choice):
    """A choice where only the numbers with a name are allowed."""

    def store(self, value, bits):
        if type(value) is not int or value not in self.options:
            raise EditError(f"{self.label} has to be one of the choices in the list.")
        return super().store(value, bits)


class Dial(Number):
    """A number on a scale between two `ends`. `names` is for scales where every step has a name."""

    def __init__(self, code, label, high, ends, names=None):
        super().__init__(f.STRATEGIES, code, label, 0, high)
        self.ends, self.names = ends, names

    def describe(self, bits):
        return {**super().describe(bits), "kind": "dial", "ends": self.ends, "names": self.names}


def _option(code, label, *names):
    return Option(f.STRATEGIES, code, label, dict(enumerate(names)))


def _pressure(code, label, *names):
    return Dial(code, label, len(names) - 1, [names[0], names[-1]], names)


def _dials(unit, name, ends, codes):
    return {f"{unit}:{i}": Dial(code, f"{name}, {low} / {high}", 8, [low, high])
            for i, ((low, high), code) in enumerate(zip(ends, codes.split()))}


LINE_ENDS = [("Carry", "Dump"), ("NZ Trap", "Forecheck"), ("Cycle", "Shoot"), ("Efficiency", "Energy"), ("Don't block", "Block")]
PAIR_ENDS = [("Hold line", "Pinch"), ("Cycle", "Shoot")]
LINES = [("eRIF", "CaPK TTSs IYiC GcXB Jfbj"), ("LIlj", "TypP OHMx NMIj rARc YDBq"),
         ("ALBZ", "RNez QUDF PPzP BbGY KYqG"), ("CPwO", "cCAZ ZLFn CQJx kgEy fjUw")]
PAIRS = ["KhBQ LocO", "bFXp GwSz", "ZWQF IPNb"]

FIELDS = {
    "forecheck": _option("RBGh", "Forecheck", "Weak Side Lock", "2-3", "1-2-2 Passive", "1-2-2 Aggressive"),
    "neutral": _option("uAeC", "Neutral Zone", "1-3-1", "1-4", "1-2-2 Red Line", "1-2-2 Blue Line"),
    "defense": _option("rKer", "Defensive Strategy", "Collapsing", "Staggered", "Tight Point"),
    "powerPlay": _option("bame", "Power Play", "Shooting", "Overload", "Umbrella"),
    "penaltyKill": _option("NzPy", "Penalty Kill", "Passive Box", "Large Box", "Diamond"),
    "offPressure": _pressure("TTVS", "Offensive Pressure", "Defend Lead", "Conservative", "Standard", "Aggressive", "Full Attack"),
    "defPressure": _pressure("xKvv", "Defensive Pressure", "Protect Net", "Contain Puck", "Normal", "Puck Side Attack", "High Pressure"),
    "trap": Dial("asrd", "NZ Trap / Forecheck", 7, ["NZ Trap", "Forecheck"]),
    "ppCarry": Dial("JWjc", "Power Play Carry / Dump", 8, ["Carry", "Dump"]),
    **{key: field for n, (style, codes) in enumerate(LINES, 1) for key, field in {
        f"line{n}:style": _option(style, f"Line {n} Style", "Overload (rush offense)", "Crash The Net", "Behind The Net"),
        **_dials(f"line{n}", f"Line {n}", LINE_ENDS, codes)}.items()},
    **{key: field for n, codes in enumerate(PAIRS, 1) for key, field in _dials(f"pair{n}", f"Pair {n}", PAIR_ENDS, codes).items()},
}


class Strategies:
    def __init__(self, db):
        self.db = db
        table = db.get_table(f.STRATEGIES)
        self.bits = {x.name: x.bit_count for x in table.fields} if table else {}

    def _rows(self, team):
        """The team's row, and the copy of it that a file with a season in progress has."""
        tables = filter(None, map(self.db.get_table, (f.STRATEGIES, f.SEASON_STRATEGIES)))
        return [r for table in tables for r in table.records if r.get_int("vfEq") == team]

    def schema(self):
        return {key: {"key": key, **field.describe(self.bits[field.code])}
                for key, field in FIELDS.items() if field.code in self.bits}

    def data(self, team):
        """The values of a team, or None if the roster has none for it."""
        rows = self._rows(team)
        return {key: field.show(rows[0].get_int(field.code)) for key, field in FIELDS.items()
                if field.code in self.bits} if rows else None

    def edit(self, team, changes):
        """Changes some of a team's strategies. If any of it is refused, nothing is changed."""
        rows, writes = self._rows(team), []
        if not rows:
            raise EditError("This roster has no strategies for that team.")
        if not isinstance(changes, dict):
            raise EditError("Bad request.")
        for key, value in changes.items():
            field = FIELDS.get(key)
            if not field or field.code not in self.bits:
                raise EditError(f"{key} can't be changed for this team.")
            writes.append((field.code, field.store(value, self.bits[field.code])))
        for r in rows:
            for code, value in writes:
                r.set(code, str(value))
        self.db.dirty = self.db.dirty or bool(writes)
