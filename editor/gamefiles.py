"""Finds pictures and names in the game's own files: the person's mod first, then the original game.

Only textures the person imports and the language file are ever written, and only to the mod's folder. Each folder can be
a USRDIR folder or the folder around it, from the PS3 or Xbox 360 game, with its files loose, still in .big archives, or both.
"""

import os
import re
import struct
from functools import lru_cache
from itertools import islice
from pathlib import Path

from .dbfile import _stamp
from . import archives, images, masks, menuart
from .images import ImageError
from .loc import Loc

KINDS = {"mod": "your mod", "original": "the original game"}
TEXTURES = (".rpsgl", ".rx2")  # PS3 and Xbox 360
ART = "fe/ion/artassets"
CARDS = f"{ART}/playerheads"
# Cards from here up are the silhouettes of players without one of their own.
SILHOUETTES = 60000
LANGUAGE = "fe/loc/nhl_eng_us.db"
# Mask styles that wear the paint of another style.
SAME_PAINT = {8: 0}
# Stands in for the player's own colors on gear that has no picture in the menus.
COLORS = [(235, 235, 235), (40, 40, 44), (150, 152, 158)]

# Where each kind of picture is: the file in the menus, then the texture players wear.
# {} is the item's number. Gear that is dyed has a texture with the details and up to three color masks.
MENU = {
    "pads": f"{ART}/createplayer/pads/pads{{}}",
    "blocker": f"{ART}/createplayer/blocker/blocker{{}}",
    "trapper": f"{ART}/createplayer/trapper/trapper{{}}",
    "goaliestick": f"{ART}/createplayer/goaliestick/goaliestick{{}}",
    "gloves": f"{ART}/createplayer/gloves/gloves{{}}",
    "helmet": f"{ART}/createplayer/helmet/helmet{{}}",
    "logo": f"{ART}/teamlogos/t{{}}",
}
JERSEY = f"{ART}/jerseys/jersey_{{}}_{{}}_{{}}"  # the cut, the art number and the variant
# The game's own names, by the art abbreviation of a team, and by the numbers of a jersey.
TEAM_KEYS = {
    "NHLTeamName_{}": "Full name", "NHLCityName_{}": "City", "NHLTeamName_Abbr3_{}": "Abbreviation",
    "TEAMLINE1_{}": "Name, line 1", "TEAMLINE2_{}": "Name, line 2", "TXT_NICKNAME_{}": "Nickname",
    "TXT_NICKNAME_ALT_{}": "Short nickname", "NICKLINE1_{}": "Nickname, line 1", "NICKLINE2_{}": "Nickname, line 2",
    "X_XLA_TEAM_{}": "X_XLA abbreviation",
}
RARE_KEYS = ("NICKLINE1_{}", "NICKLINE2_{}", "X_XLA_TEAM_{}")  # only some of the game's own teams have these
JERSEY_KEY = "Vintage_{}_{}_{}"
DYED = {
    "pads": ("rendering/goaliepad/goaliepad_{}_0_dm", "rendering/goaliepad/goaliepad_{}_{}_tm"),
    "blocker": ("rendering/blocker/blocker_0_{}_0_dm", "rendering/blocker/blocker_0_{}_{}_tm"),
    "trapper": ("rendering/trapper/trapper_0_{}_0_dm", "rendering/trapper/trapper_0_{}_{}_tm"),
    "goaliestick": ("rendering/goaliestick/goaliestick_{}_dm", "rendering/goaliestick/goaliestick_{}_tm"),
    "gloves": ("rendering/glove/glove_{}_0_dm", "rendering/glove/glove_{}_{}_tm"),
    "helmet": ("rendering/helmet/helmet_0_{}_0_dm", "rendering/helmet/helmet_0_{}_tm"),
}
# Gear as it goes on the 3D models. The first {} of blockers and trappers is the hand. Files that start with
# "fe" are the same pictures twice as large, for the menus.
MODELED = {
    "pads": "rendering/goaliepad/{}goaliepad_{}_{}",
    "blocker": "rendering/blocker/{}blocker_{}_{}_{}",
    "trapper": "rendering/trapper/{}trapper_{}_{}_{}",
    "gloves": "rendering/glove/{}glove_{}_{}",
}
HANDED = ("blocker", "trapper")
ONE_MASK = {"stick": "goaliestick", "helmet": "helmet"}  # gear with three colors, and its name in DYED
MOST_MASKS = 3
# Models of smaller parts. {} is the hand, for a skate's tongue how it's worn, and for a chin strap the helmet,
# and for the parts of a mask its style.
# Visors have the helmet and then the style.
PARTS = {
    "blade": "rendering/goaliestick/goaliesticktape_0_2",
    "playerstick": "rendering/playerstick/playerstick_{}_2",
    "playertape": "rendering/playerstick/playersticktape_{}_2",
    "tongue": "rendering/skate/skatetongue_{}_2",
    "laces": "rendering/skate/skatelace_2",
    "chinstrap": "rendering/helmet/chinstrap_{}_2",
    "visor": "rendering/helmet/visor_{}_{}_2",
    "mask": "rendering/goaliehelmet/helmet_{}_2",
    "cage": "rendering/goaliehelmet/cage_{}_0_2",
    "neck": "rendering/goaliehelmet/throatprotector_{}_0_2",
    # A skater's uniform, by the cut of the jersey: 0 is Classic and 1 is Edge. They're all posed for the same player.
    "jersey": "rendering/jersey/jersey_0_{}_2_0_0_2",
    "collarlaces": "rendering/jersey/jerseytie_0_{}_2",
    "pants": "rendering/pant/pant_0_{}_0_2",
    "socks": "rendering/sock/playersock_{}_2",
}
WORN = {
    "stick": "rendering/playerstick/texlib_{}",
    "skate": "rendering/skate/texlib_{}",
}
# Gear that comes in its own colors. A visor's number is its tint.
READY = {"playerstick": WORN["stick"], "skates": WORN["skate"], "visor": "rendering/helmet/visor_{}_cm"}
MASK = "rendering/goaliehelmet/goaliehelmet_{}_{}_cm"

# The game's name for each league, by its number in fields.LEAGUES, under every key it uses, with what the original says.
# A mod may rename only some of them, so the first one that isn't the original's counts.
LEAGUE_KEYS = {
    0: {"NHL": "NHL", "TXT_NHL": "NHL"},
    7: {"ahl": "AHL", "TXT_AHL": "AHL"},
    20: {"OHL": "OHL", "TXT_OHL": "OHL"},
    31: {"WHL": "WHL", "TXT_WHL": "WHL"},
    27: {"QMJHL": "QMJHL", "TXT_QMJHL": "QMJHL"},
    18: {"elitserien": "SHL", "TXT_ELITE_LEAGUE_ABBREV": "SHL"},
    16: {"SMLIIGA": "Liiga", "CHTM_LEAGUE_FINNISH": "Liiga"},
    17: {"DEL": "DEL", "TXT_LEAGUE_DEL": "DEL"},
    15: {"TXT_LEAGUE_SWISS_LEAGUE": "National League"},
    14: {"TXT_LEAGUE_O2_EXTRALIGA": "Extraliga ledniho hokeje"},
    19: {"TXT_LEAGUE_NORWAY": "Norway", "Norway": "Norway"},
    38: {"National": "National", "International": "International", "TXT_INTERNATIONAL": "International"},
}

# Keys for the names of goalie gear, by its number. The game has these lists in its program, EBOOT.BIN.
PADS = {
    11: "vaughnvelocityiceberg", 19: "vaughnvelocityv3", 22: "rbkpremiere3", 25: "vaughnpulse", 26: "vaughn7700",
    34: "briansbeast", 36: "koho700", 38: "vaughnv4", 46: "vaughnvintage7600", 49: "vaughnvision9500",
    52: "vaughnv47600lgcpro", 55: "rbkpremiere4", 59: "brianshseries", 60: "vaughn7800", 61: "vaughn7800diamond",
    62: "vaughn7990", 64: "koho588", 65: "ccmextremeflexpro", 66: "briansgnetik", 67: "briansvintage",
    69: "vaughnventuslt90", 70: "warriorritualg2", 74: "warriorritualg2euro", 75: "ccmretro", 76: "rbkxlt",
    77: "bauersupremetotalonenxg", 78: "brianssubzero2", 79: "vaughnv6", 80: "ccmextremeflex2", 81: "briansgnetik2",
    82: "bauerreactor9000", 83: "kohorevolution587", 84: "bauersupremetotalonenxgvintage", 85: "vaughnventuslt98",
    86: "vaughnvintagestock", 87: "ccmgppremier", 88: "brianssubzero3",
}
GOALIE_STICKS = {
    15: "sherwoodt100", 18: "kohogoalstick", 21: "vaughnvgs7600", 22: "vaughnvgs8800", 25: "brianszerogfoam",
    28: "warriorritual", 30: "ccm500", 31: "briansgnetik", 35: "ccmretro", 36: "bauersupremetotalonenxg", 37: "busch",
    38: "warriorswaggerprost", 39: "ccmextremeflex2pro", 40: "sherwoodgs360", 41: "sherwoodgs650", 43: "bauerreactor9000",
}
# Blockers and trappers have the numbers of the pads they go with.
GEAR_KEYS = {"pads": PADS, "blocker": PADS, "trapper": PADS, "goaliestick": GOALIE_STICKS}


class FolderError(Exception):
    """That folder can't be used. The message is written for the person."""


# ── Places files can be ────────────────────────────────────────────────────

class _Loose:
    def __init__(self, root):
        self.root = root
        self.lists = {}

    def list(self, folder):
        """{name in lowercase: path}"""
        if folder not in self.lists:
            try:
                with os.scandir(self.root / folder) as entries:
                    self.lists[folder] = {e.name.lower(): e.path for e in entries}
            except OSError:
                self.lists[folder] = {}
        return self.lists[folder]

    def read(self, folder, name):
        with open(self.list(folder)[name], "rb") as f:
            return f.read(archives.MAX_SIZE)

    def stamp(self, folder, name):
        path = self.list(folder)[name]
        info = os.stat(path)
        return f"{path}|{info.st_mtime_ns}|{info.st_size}"


class _Packed:
    def __init__(self, path):
        self.archive = archives.Archive(path)
        info = os.stat(path)
        self.id = f"{path}|{info.st_mtime_ns}|{info.st_size}"
        self.folders = {}
        for name in self.archive.files:
            folder, _, file = name.rpartition("/")
            self.folders.setdefault(folder, {})[file] = name

    def list(self, folder):
        return self.folders.get(folder.lower(), {})

    def read(self, folder, name):
        return self.archive.read(self.list(folder)[name])

    def stamp(self, folder, name):
        return f"{self.id}|{folder}/{name}"


def _is_game(folder):
    return (folder / "fe").is_dir() or (folder / "rendering").is_dir() or any(
        (folder / name).is_file() for name in ("cache.big", "cacheboot.big", "patch.big"))


def game_root(path):
    """The folder with the game's files in it, at or just below the chosen one."""
    path = Path(path)
    for folder in (path, path / "USRDIR", path / "PS3_GAME" / "USRDIR"):
        if _is_game(folder):
            return folder
    raise FolderError(f"There are no game files in {path.name or path}. Choose the folder that has "
                      "the game's fe and rendering folders or its .big files in it, such as USRDIR.")


def _places(root):
    """Loose files win over archives, and the title update over the original disc."""
    found = [_Loose(root)]
    try:
        packed = sorted(root.glob("*.big"), key=lambda p: (p.name.lower() != "patch.big", p.name.lower()))
        updates = sorted((p for p in root.glob("Title Update*") if p.is_dir()), key=lambda p: p.name, reverse=True)
    except OSError:
        packed, updates = [], []
    for path in packed:
        try:
            found.append(_Packed(path))
        except (OSError, ValueError):
            pass  # an archive of another kind, or one we don't know
    return [place for update in updates if _is_game(update) for place in _places(update)] + found


# ── Pictures ───────────────────────────────────────────────────────────────

class GameFiles:
    """The mod and the original game together. Every picture comes from the mod if it has one."""

    def __init__(self, mod=None, original=None, loc=None):
        """`loc` is the mod's language file if it's open already, with changes that aren't saved."""
        self.roots, self.problems = {}, {}
        self.places = []  # (kind, place), the ones to use first at the start
        for kind, path in (("mod", mod), ("original", original)):
            try:
                self.roots[kind] = path and game_root(path)
            except FolderError as ex:
                self.problems[kind] = str(ex)
            if self.roots.get(kind):
                self.places += [(kind, place) for place in _places(self.roots[kind])]
        self._open_locs(loc)
        self._cards = [(place, self._card_files(place)) for _, place in self.places]
        self._draw = lru_cache(maxsize=600)(self._draw)
        self._remade = lru_cache(maxsize=None)(self._remade)

    def __bool__(self):
        return bool(self.places)

    @staticmethod
    def _card_files(place, cards=CARDS):
        """{card number: (folder, file)}"""
        found = {}
        for bucket in sorted(place.list(cards)) if isinstance(place, _Loose) else sorted(
                folder.rpartition("/")[2] for folder in place.folders if folder.startswith(cards + "/")):
            folder = f"{cards}/{bucket}"
            for name in place.list(folder):
                if m := re.fullmatch(r"p(\d+)\.big", name):
                    found.setdefault(int(m.group(1)), (folder, name))
        return found

    @staticmethod
    def _numbers(place, pattern, endings):
        folder, _, name = pattern.rpartition("/")
        shape = re.compile(re.escape(name).replace(r"\{\}", r"(\d+)") + f"(?:{'|'.join(map(re.escape, endings))})")
        return {tuple(map(int, m.groups())) for m in map(shape.fullmatch, place.list(folder)) if m}

    def available(self):
        """The numbers that have a picture, for each kind. Masks are listed as "style_paint". Goalie gear only counts
        with its textures, as the original's menus also have pictures of gear that isn't in the game."""
        found = {kind: set() for kind in (*MENU, *WORN)}
        dyed = {kind: [(set(), pattern) for pattern in patterns] for kind, patterns in DYED.items()}
        masks, jerseys = set(), set()
        for _, place in self.places:
            for kind, pattern in MENU.items():
                found[kind] |= {n for n, in self._numbers(place, pattern, (".big",))}
            for kind, pattern in WORN.items():
                found[kind] |= {n for n, in self._numbers(place, pattern, TEXTURES)}
            for parts in dyed.values():
                for part, pattern in parts:
                    part |= {n for n, *zone in self._numbers(place, pattern, TEXTURES) if not any(zone)}
            masks |= self._numbers(place, MASK, TEXTURES)
            jerseys |= self._numbers(place, JERSEY, (".big",))
        for kind, parts in dyed.items():
            textured = set.intersection(*(part for part, _ in parts))
            found[kind] = textured if kind in GEAR_KEYS else found[kind] | textured
        masks |= {(style, paint) for style, other in SAME_PAINT.items() for used, paint in masks if used == other}
        return {**{kind: sorted(numbers) for kind, numbers in found.items() if numbers},
                "card": sorted(set().union(*(cards for _, cards in self._cards))),
                "mask": [f"{style}_{paint}" for style, paint in sorted(masks)],
                "jersey": ["_".join(map(str, numbers)) for numbers in sorted(jerseys)]}

    def new_masks(self):
        """The masks, as (style, paint), that the mod has and the original game doesn't. Empty if that isn't known."""
        if not all(self.roots.get(kind) for kind in KINDS):
            return set()
        mod, original = (set().union(*(self._numbers(place, MASK, TEXTURES) for which, place in self.places if which == kind))
                         for kind in KINDS)
        return mod - original if original else set()

    def _file(self, path, endings, only=None):
        """(place, folder, name) of a file, from the first place that has it, or None. `only` looks in one game."""
        folder, _, name = path.rpartition("/")
        for kind, place in self.places:
            if only and kind != only:
                continue
            have = place.list(folder)
            for ending in endings:
                if (file := (name + ending).lower()) in have:
                    return place, folder, file
        return None

    def _find(self, kind, number):
        """(how to draw it, the files it needs), or None if neither game has it."""
        if kind == "card":
            return next((("menu", [(place, *cards[number])]) for place, cards in self._cards if number in cards), None)
        if kind == "mask":
            file = self._mask_paint(*number)
            return ("worn", [file]) if file else None
        if kind == "jersey":
            file = self._file(JERSEY.format(*number), (".big",))
            return ("menu", [file]) if file else None
        menu = kind in MENU and self._file(MENU[kind].format(number), (".big",))
        worn = kind in WORN and self._file(WORN[kind].format(number), TEXTURES)
        if worn:
            return "worn", [worn]
        if kind in DYED and (not menu or self._remade(kind, number)):
            details, mask = DYED[kind]
            masks = self._masks([mask.format(number, i) for i in range(MOST_MASKS if mask.count("{}") == 2 else 1)])
            details = self._file(details.format(number), TEXTURES)
            if details and masks:
                return "dyed", [details, *masks]
        return ("menu", [menu]) if menu else None

    def _mask_paint(self, style, paint):
        return self._file(MASK.format(style, paint), TEXTURES) or (
            self._file(MASK.format(SAME_PAINT[style], paint), TEXTURES) if style in SAME_PAINT else None)

    def write_mask(self, style, paint, dds):
        """Puts a .dds picture into the mod as a mask paint. It replaces the mod's own file, or becomes a new one, and
        the original game's file is left alone. Returns (path, whether it replaced one)."""
        if style in SAME_PAINT:
            raise FolderError("Goalies with this style wear no mask, so it has no paint.")
        path = MASK.format(style, paint)
        return self.write_texture(path, lambda old: masks.from_dds(dds, path.rpartition("/")[2]))

    def free_card(self, taken):
        """The first card number that has no file and isn't in `taken`."""
        used = set(taken).union(*(cards for _, cards in self._cards))
        return next(number for number in range(1, SILHOUETTES) if number not in used)

    def write_card(self, number, pictures):
        """Puts a player card into the mod. `pictures` has a Texture for each folder of cards. Every file is made before
        the first is written. Returns [(path, whether it replaced one)]."""
        if not self.roots.get("mod"):
            raise FolderError(self.problems.get("mod") or "Choose the folder with your mod files first, under Game files.")
        made = {}
        for name, picture in pictures.items():
            cards = f"{ART}/{name}"
            found = [(kind, self._card_files(place, cards), place) for kind, place in self.places]
            folder = next((files[number][0] for _, files, _ in found if number in files),
                          f"{cards}/{'p0_4000' if number <= 4000 else 'p4001_8000' if number <= 8000 else 'p8001_12000'}")
            made[f"{folder}/p{number}"] = menuart.replace_as_is(self._card_base(number, found), picture)
        return [self.write_texture(path, lambda old, data=data: data) for path, data in made.items()]

    def _card_base(self, number, found):
        """The file a card is made from: its own, or else another one, as they only differ in the picture and in the
        numbers of what's inside."""
        for wanted in ((number,), (1,), None):
            for kind, files, place in found:
                for one in wanted or islice(files, 5):
                    data = self.bytes_of((place, *files[one])) if one in files else None
                    try:
                        if data and menuart.picture(data):
                            return data
                    except menuart.XboxFile:
                        # The original can be the Xbox 360 game, but a mod for that can't use these cards.
                        if kind == "mod":
                            raise
                    except ImageError:
                        pass  # a damaged one
        raise FolderError("Your game files have no PS3 player cards to start from. Choose the folder with the original "
                          "game's files under Game files.")

    def write_texture(self, path, change, ending=None):
        """Puts a changed file into the mod. `path` has no ending. `change` gets the mod's file, or else the original
        game's, or None if neither has it, and returns the new one. The mod's own file is replaced and kept as a .bak
        file the first time, and the original game's is left alone. Returns (path, whether it replaced one).
        `ending` is for files that don't have the usual one of their folder."""
        root = self.roots.get("mod")
        if not root:
            raise FolderError(self.problems.get("mod") or "Choose the folder with your mod files first, under Game files.")
        folder, _, name = path.rpartition("/")
        ending = ending or (".big" if path.startswith("fe/") else ".rpsgl")
        # Mods without files of this sort can still be told apart by the original game's.
        for kind in KINDS:
            endings = {ending for which, place in self.places if which == kind
                       for file in place.list(folder) for ending in TEXTURES if file.endswith(ending)}
            if endings:
                if ".rpsgl" not in endings:
                    raise FolderError("Textures can only be imported into a PS3 mod, and these are Xbox 360 files.")
                break
        file = self._file(path, (ending,), "mod")
        loose = file and isinstance(file[0], _Loose)
        target = file[0].list(folder)[file[2]] if loose else str(root / folder / f"{name}{ending}")
        source = file or self._file(path, (ending,))
        old = source and self.bytes_of(source)
        if source and old is None:
            raise FolderError(f"{name}{ending} couldn't be read, so nothing was changed.")
        masks.write(target, change(old), backup=True)
        return target, bool(loose)

    def texture_file(self, path):
        """(which game it's from, the file) for a path without its ending, or None. PS3 files only."""
        file = self._file(path, (".big" if path.startswith("fe/") else ".rpsgl",))
        return (next(kind for kind, place in self.places if place is file[0]), file) if file else None

    def numbers(self, pattern):
        """The numbers of all the PS3 files with a path like this one, which has a {} for each number."""
        ending = ".big" if pattern.startswith("fe/") else ".rpsgl"
        return set().union(*(self._numbers(place, pattern, (ending,)) for _, place in self.places))

    def _masks(self, paths):
        """The color masks of one item, up to the first that is missing. A mod that brings its own first mask
        may need fewer than the original, whose other masks then belong to different gear."""
        found = []
        for path in paths:
            file = self._file(path, TEXTURES)
            if not file or found and self._is_loose_mod(found[0]) and not self._is_mod(file):
                break
            found.append(file)
        return found

    def _is_mod(self, file):
        return any(kind == "mod" and place is file[0] for kind, place in self.places)

    def _is_loose_mod(self, file):
        return isinstance(file[0], _Loose) and self._is_mod(file)

    def model(self, kind, *which):
        """The model of a part, such as the tape on a stick, as the game stores it, or None."""
        fits = kind in PARTS and PARTS[kind].count("{}") == len(which)
        file = self._file(PARTS[kind].format(*which), TEXTURES) if fits else None
        return self.bytes_of(file) if file else None

    def layers(self, kind, number, side=0):
        """The details and then the color masks of gear, for its 3D model, or None. `side` is the hand of a blocker
        or trapper, or the style of a goalie's mask."""
        if kind == "mask":
            file = self._mask_paint(side, number)
            return self._pictures([[file]] if file else [])
        if kind in READY:
            file = self._file(READY[kind].format(number), TEXTURES)
            return self._pictures([[file]] if file else [])
        if kind in ONE_MASK:
            details, mask = (self._file(path.format(number), TEXTURES) for path in DYED[ONE_MASK[kind]])
            return self._pictures([[details, mask]] if details and mask else [])
        if kind not in MODELED:
            return None
        def path(size, end):
            return MODELED[kind].format(size, *((side,) if kind in HANDED else ()), number, end)
        sets = []
        for size in ("fe", ""):
            details = self._file(path(size, "0_dm"), TEXTURES)
            masks = self._masks([path(size, f"{i}_tm") for i in range(MOST_MASKS)])
            if details and masks:
                sets.append([details, *masks])
        # The large ones, unless the mod only changed the small ones.
        sets.sort(key=lambda files: -any(map(self._is_loose_mod, files)))
        return self._pictures(sets)

    @staticmethod
    def _pictures(sets):
        """The textures in the first set of files that can be read, or None."""
        for files in sets:
            try:
                return [images.read(archives.unpack(place.read(folder, name))) for place, folder, name in files]
            except (OSError, ValueError, IndexError, struct.error):
                continue
        return None

    def _remade(self, kind, number):
        """Whether the mod changed gear but left the original's menu picture of it, which now shows something else."""
        if self._file(MENU[kind].format(number), (".big",), "mod"):
            return False
        for path in (part.format(number, 0) for part in DYED[kind]):
            mod, original = (self._file(path, TEXTURES, which) for which in ("mod", "original"))
            if mod and self.bytes_of(mod) != (original and self.bytes_of(original)):
                return True
        return False

    @staticmethod
    def bytes_of(file):
        """What is in a file, without its compression, or None if it can't be read."""
        place, folder, name = file
        try:
            return archives.unpack(place.read(folder, name))
        except (OSError, ValueError, IndexError, struct.error):
            return None

    def look(self, kind, number):
        """Text that changes when the files behind a picture do. None if there is no picture."""
        found = self._find(kind, number)
        if not found:
            return None
        try:
            return "&".join(place.stamp(folder, name) for place, folder, name in found[1])
        except OSError:
            return None

    def picture(self, kind, number):
        """PNG bytes, or None."""
        looked = self.look(kind, number)
        return self._draw(kind, number, looked) if looked else None

    def _draw(self, kind, number, stamp):
        how, files = self._find(kind, number)
        try:
            data = [archives.unpack(place.read(folder, name)) for place, folder, name in files]
            if how == "menu":
                lines = images.rows(images.read(archives.first(data[0], (b"DDS ", b"XPR2"))))
                return images.png(images.trim(lines))
            if how == "dyed":
                details, *masks = (images.quarter(images.read(d)) for d in data)
                return images.png(images.dyed(details, masks, COLORS))
            return images.png(images.rows(images.read(data[0], 256), alpha=False))
        except (OSError, ValueError, IndexError, struct.error):
            return None

    def texture(self, kind, number):
        """A stick or skate texture as the game stores it, or None."""
        found = self._find(kind, number) if kind in ("stick", "skate") else None
        if not found:
            return None
        place, folder, name = found[1][0]
        try:
            texture = images.read(archives.unpack(place.read(folder, name)))
        except (OSError, ValueError, IndexError, struct.error):
            return None
        return texture if texture.kind in images.BLOCKS else None

    def _open_locs(self, loc):
        """Reads the language files: [(kind, Loc)], the ones to use first at the start."""
        self.locs = []
        folder, _, name = LANGUAGE.rpartition("/")
        for kind, place in self.places:
            if name in place.list(folder):
                try:
                    path = place.list(folder)[name] if isinstance(place, _Loose) else None
                    stamp = path and _stamp(path)
                    self.locs.append((kind, Loc(archives.unpack(place.read(folder, name)), path, stamp)))
                except (OSError, ValueError, IndexError, struct.error):
                    pass
        self.loc, root = loc, self.roots.get("mod")
        if loc:
            self.locs = [("mod", loc), *(pair for pair in self.locs if pair[0] != "mod" or pair[1].path != loc.path)]
        elif self.locs and root:
            kind, first = self.locs[0]
            if kind == "mod" and first.path:
                self.loc = first
            else:  # the mod gets a file of its own, which starts as a copy
                self.loc = Loc(first.data, str(root / folder / name))
                self.locs.insert(0, ("mod", self.loc))

    def original_loc(self):
        return next((loc for kind, loc in self.locs if kind == "original"), None)

    def editable_loc(self):
        """The mod's language file."""
        if not self.loc:
            raise FolderError(self.problems.get("mod") or ("Neither game folder has the language file, " + LANGUAGE + "."
                              if self.roots.get("mod") else "Choose the folder with your mod files first, under Game files."))
        return self.loc

    def _texts(self, keys):
        """{key: text} from each language file, the mod's first."""
        for _, loc in self.locs:
            # Some files have the key itself, or most of it, where a text is missing.
            texts = {key: " ".join(re.sub("[®™]", "", text).split()) for key, text in loc.find(keys).items()}
            yield {key: text for key, text in texts.items() if text and not key.endswith(text)}

    def leagues(self):
        """{number in fields.LEAGUES: name} for the leagues that a mod, or the original's language file, has renamed."""
        names = {}
        for texts in self._texts([key for keys in LEAGUE_KEYS.values() for key in keys]):
            for group, keys in LEAGUE_KEYS.items():
                if renamed := [texts[key] for key, stock in keys.items() if texts.get(key, stock) != stock]:
                    names[group] = renamed[0]
            break
        return names

    def team_texts(self, art):
        """[{"key", "what", "text"}] for the texts that go with an art abbreviation. The text is None if there is none."""
        if not self.loc or not art:
            return []
        keys = {pattern.format(art): pattern for pattern in TEAM_KEYS}
        found = self.loc.find(keys)
        return [{"key": self.loc.spelled(key), "what": TEAM_KEYS[pattern], "of": pattern[:-3], "text": found.get(key)}
                for key, pattern in keys.items() if key in found or pattern not in RARE_KEYS]

    def jersey_names(self, jerseys):
        """{"cut_art_variant": name} for jerseys that have a name of their own."""
        keys = {JERSEY_KEY.format(*jersey.split("_")): jersey for jersey in jerseys}
        names = {}
        for texts in self._texts(keys):
            names = {**{keys[key]: text for key, text in texts.items()}, **names}
        return names

    def gear_names(self):
        """{kind of goalie gear: {number: name}}. The names of some gear are only in the title update's file."""
        wanted, texts = {key for keys in GEAR_KEYS.values() for key in keys.values()}, {}
        for found in self._texts(wanted):
            texts = {**found, **texts}
            if len(texts) == len(wanted):
                break
        return {kind: {number: texts[key] for number, key in keys.items() if key in texts}
                for kind, keys in GEAR_KEYS.items()}

    def summary(self, kind):
        """What one of the folders has, for the start screen."""
        own = [place for which, place in self.places if which == kind]
        def count(patterns, endings):
            return sum(len(set().union(*(self._numbers(place, pattern, endings) for place in own)))
                       for pattern in patterns)
        return {
            "cards": len(set().union(*(self._card_files(place) for place in own))),
            "gear": count([WORN["stick"], WORN["skate"], MASK, *(details for details, _ in DYED.values())], TEXTURES),
            "names": any(LANGUAGE.rpartition("/")[2] in place.list(LANGUAGE.rpartition("/")[0]) for place in own),
        }
