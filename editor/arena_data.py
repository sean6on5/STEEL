"""Edits what an arena is: the values of its row in Arenas.

The names are the game's own, from nhlng-meta.xml. Which file a number is for comes from comparing the numbers in the
game's roster with those in the names of its files.
"""

from . import fields as f
from .player_form import Choice, EditError, Flag, Number, Text

FIELDS = {
    "name": Text(f.ARENAS, "bAFc", "Arena Name"),
    "city": Text(f.ARENAS, "bhQD", "City"),
    "capacity": Number(f.ARENAS, "wCAJ", "Capacity", 0, 131071),
    "attendance": Number(f.ARENAS, "TiNo", "Attendance %", 0, 100),
    # In the original game, 0 is every arena in North America and 1 every one in Europe.
    "type": Choice(f.ARENAS, "dxQr", "Arena Type", {0: "0: North America", 1: "1: Europe"}),
    "stanchion": Flag(f.ARENAS, "TeAh", "Stanchion"),
    "art": Number(f.ARENAS, "hDRl", "Arena Art ID", 0, 1023),
    "line": Number(f.ARENAS, "bEYE", "Center Line", 0, 63),
    "logo": Number(f.ARENAS, "KFqt", "Center Ice Logo", 0, 1023),
    "bounce": Number(f.ARENAS, "nyDr", "Bounce Map", 0, 1023),
    "ring": Number(f.ARENAS, "rgEi", "Power Ring", 0, 1023),
    "puck": Number(f.ARENAS, "ZGZN", "Puck", 0, 1023),
    "cityAudio": Number(f.ARENAS, "UAEa", "City Audio ID", 0, 2047),
    "arenaAudio": Number(f.ARENAS, "ouSN", "Arena Audio ID", 0, 1023),
    "chant": Number(f.ARENAS, "psTs", "Chant Audio ID", 0, 511),
    "goal": Number(f.ARENAS, "KRxJ", "Goal Horn", 0, 511),
    "period": Number(f.ARENAS, "ClpB", "Period Horn", 0, 511),
}
# The file each number is for. An arena's art is several, and this is the building.
FILES = {
    "art": "rendering/stadium/stadium_{}_container_0",
    "line": "rendering/icesurface/ice_cline_{}_cm",
    "bounce": "rendering/icesurface/icesurface_{}_bm",
    "ring": "rendering/effects/powerring_{}_0",
    "puck": "rendering/puck/puck_{}_cm",
    "chant": "audio/sfx/{:03}_chant",
    "goal": "audio/sfx/{:03}_goal",
    "period": "audio/sfx/{:03}_period",
}
ENDINGS = (".rpsgl", ".rx2", ".abk")


class ArenaData:
    def __init__(self, roster):
        self.roster = roster

    def _arena(self, arena):
        for r in self.roster._records(f.ARENAS):
            if r.get_int("vfEq") == arena:
                return r
        raise EditError("That arena isn't in this roster.")

    def _bits(self):
        return {x.name: x.bit_count for x in self.roster.db.get_table(f.ARENAS).fields}

    def schema(self):
        """The fields this file has, and what each may be."""
        bits = self._bits()
        return {"fields": {key: field.describe(bits[field.code]) for key, field in FIELDS.items() if field.code in bits}}

    def data(self, arena):
        r, bits = self._arena(arena), self._bits()
        return {key: r.get(field.code).strip() if isinstance(field, Text) else field.show(r.get_int(field.code))
                for key, field in FIELDS.items() if field.code in bits}

    def edit(self, arena, changes):
        """Changes some of an arena's values. If any of them is refused, nothing is changed."""
        r, bits, writes = self._arena(arena), self._bits(), []
        if not isinstance(changes, dict):
            raise EditError("Bad request.")
        for key, value in changes.items():
            field = FIELDS.get(key)
            if not field or field.code not in bits:
                raise EditError(f"{key} can't be changed for this arena.")
            stored = field.store(value, bits[field.code])
            if key == "name" and not stored:
                raise EditError("An arena needs a name.")
            writes.append((field.code, stored))
        for code, stored in writes:
            r.set(code, str(stored))
        if writes:
            self.roster.db.dirty = True
            self.roster.renewed_arenas()
        return self.data(arena)


def files(game, values):
    """{key: {"name", "from"}} for the numbers that are for a file. "from" is None if neither game has it."""
    found = {}
    for key, path in FILES.items():
        if values.get(key) is not None:
            path = path.format(values[key])
            file = game._file(path, ENDINGS)
            ending = ".abk" if path.startswith("audio/") else ".rpsgl"
            found[key] = {"name": file[2] if file else path.rpartition("/")[2] + ending,
                          "from": ("mod" if game._is_mod(file) else "original") if file else None}
    return found
