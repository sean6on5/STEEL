"""Reads and writes an arena's power ring, the animated light board around the stands.

A ring is seven animations, one for each thing that can happen. Each is a texture with 32 frames of 256 by 32, one below
the other. Beside each is a small file with the light it throws on the arena: 32 rows, each the average color of a frame.
The drawing is done by editor/web/ringart.js, which comes from the Power Ring Maker of the recomp project.
"""

import json
import re
import struct
from pathlib import Path

from . import dxt, fields as f
from . import images, masks, rpsgl
from .images import ImageError, Texture
from .player_form import EditError

EVENTS = ("Goal", "Power play", "Win", "Go team", "Make noise", "Logo", "Big logo")
RING, LIGHT = "rendering/effects/powerring_{}_{}", "rendering/effects/powerring_lighting_{}_{}"
WIDTH, HEIGHT, FRAMES = 256, 32, 32
SHEET = HEIGHT * FRAMES
SIZES = [(max(1, WIDTH >> i), max(1, SHEET >> i)) for i in range(11)]
PACKED = sum(Texture.size("DXT1", *size) for size in SIZES)
LAST = 1023  # the largest number the Arenas table can hold
FIRST_FREE = 100  # the original game's own numbers are below this, and from 514
SHAPE = f"A power ring's DDS has to be {WIDTH} × {SHEET}: {FRAMES} frames of {WIDTH} × {HEIGHT}, one below the other."
LARGEST_DESIGN = 4 * 1024 * 1024
FONTS = Path(__file__).resolve().parent.parent / "ring fonts"  # the user's own, listed beside the editor's
FONT_KINDS = {".ttf": "font/ttf", ".otf": "font/otf", ".woff2": "font/woff2"}
# What differs in the light's header from that of other textures: its size, and that it is uncompressed, alpha first.
_LIGHT_HEADER = {0x4C: 0x1000, 0x170: 0x408, 0x178: 0x6007, 0x17C: 0x6007, 0x180: 0x8035, 0x188: 0x200020, 0x18C: 0x1000000}


# ── Files ──────────────────────────────────────────────────────────────────

def texture(pixels):
    """The picture for the DXT1 bytes of every size, largest first."""
    if len(pixels) != PACKED:
        raise ValueError
    levels, at = [], 0
    for width, height in SIZES:
        levels.append(Texture("DXT1", width, height, pixels[at:]))
        at += len(levels[-1].pixels)
    levels[0].copies = levels[1:]
    return levels[0]


def ring_file(number, event, picture):
    name = RING.format(number, event).rpartition("/")[2]
    out = bytearray(rpsgl.single(name, picture))
    struct.pack_into(">I", out, rpsgl.FIRST + 0x18, 8)  # as in all of the game's own
    return bytes(out)


def frame_colors(picture):
    """The average (red, green, blue) of each frame."""
    small = images.quarter(picture)  # one pixel for each block, which has the same average
    line, size = small.pixels, small.width * (HEIGHT // 4) * 4
    found = []
    for at in range(0, len(line), size):
        frame = line[at:at + size]
        found.append(tuple(round(sum(frame[channel::4]) * 4 / size) for channel in (2, 1, 0)))
    return found


def light_file(number, event, colors):
    name = LIGHT.format(number, event).rpartition("/")[2]
    out = bytearray(masks.header(name))
    for at, value in _LIGHT_HEADER.items():
        struct.pack_into(">I", out, at, value)
    table, = struct.unpack_from(">I", out, 0x30)
    struct.pack_into(">I", out, table + 8, 0x1000)
    return bytes(out) + b"".join(bytes((255, *color)) * 32 for color in colors)


def _open(game, number, event):
    """(the file, its first texture that can be read), or None. Raises OSError or ValueError if it's damaged."""
    file = game._file(RING.format(number, event), (".rpsgl",))
    data = file and game.bytes_of(file)
    if not data:
        return None
    found = next((t for t in rpsgl.textures(data) if t.kind), None)
    return (data, found) if found else None


# ── The page ───────────────────────────────────────────────────────────────

def page(roster, game, arena, design):
    """What the Power Ring tab of an arena shows. `design` finds the settings a ring was last made with."""
    row = next((r for r in roster._records(f.ARENAS) if r.get_int("vfEq") == arena), None)
    if row is None:
        raise LookupError
    number = row.get_int("rgEi")
    if number is None:
        raise EditError("This roster has no power rings.")
    used = {}
    for r in roster._records(f.ARENAS):
        used.setdefault(r.get_int("rgEi"), []).append(r.get("bAFc").strip())
    others = [r.get("bAFc").strip() for r in roster._records(f.ARENAS)
              if r.get_int("rgEi") == number and r.get_int("vfEq") != arena]
    rings = []
    for event, title in enumerate(EVENTS):
        path = RING.format(number, event)
        file = game._file(path, (".rpsgl",))
        rings.append({"title": title, "file": path.rpartition("/")[2] + ".rpsgl",
                      "from": ("mod" if game._is_mod(file) else "original") if file else None})
    taken = {n for path in (RING, LIGHT) for event in range(len(EVENTS)) for (n,) in game.numbers(path.format("{}", event))}.union(used)
    ids = {r.get_int("vfEq"): r.get_int("lOnr") for r in roster._records(f.TEAMS)}
    teams = [{key: team[key] for key in ("name", "city", "colors")} | {"art": ids[team["id"]]}
             for team in roster.teams if team["arena"] == arena]
    # The art ID of the team is the easiest number to remember. 0 is what teams without art have.
    own = [team["art"] for team in teams if team["art"] and team["art"] <= LAST]
    return {"number": number, "teams": teams, "others": others, "rings": rings, "design": design(number), "fonts": fonts(),
            "free": next((n for n in (*own, *range(FIRST_FREE, LAST + 1)) if n not in taken), None),
            "ready": bool(game), "mod": bool(game.roots.get("mod"))}


def look(game, number, event):
    """Text that changes when a ring's file does, or None if there is none."""
    file = game._file(RING.format(number, event), (".rpsgl",))
    try:
        return file and file[0].stamp(*file[1:])
    except OSError:
        return None


def png(game, number, event):
    """All frames, one below the other, or None."""
    try:
        found = _open(game, number, event)
        return images.png(images.rows(rpsgl.picture(found[0], found[1].index), alpha=False)) if found else None
    except (OSError, ValueError):
        return None


def export(game, number, event):
    """(a name for the .dds, the texture)"""
    try:
        if found := _open(game, number, event):
            return f"powerring_{number}_{event}.dds", rpsgl.picture(found[0], found[1].index)
    except (OSError, ValueError):
        pass
    raise EditError("That ring can't be read. Reload the window and try again.")


# ── Saving ─────────────────────────────────────────────────────────────────

def save(game, number, pictures):
    """Puts rings and their light in the mod. `pictures` is {event: Texture}. Returns the names of the files."""
    if not 0 <= number <= LAST or not pictures or any(event not in range(len(EVENTS)) for event in pictures):
        raise ValueError
    files = {}
    for event, picture in pictures.items():
        files[RING.format(number, event)] = ring_file(number, event, picture)
        files[LIGHT.format(number, event)] = light_file(number, event, frame_colors(picture))
    for path, data in files.items():
        game.write_texture(path, lambda old, data=data: data)
    return [path.rpartition("/")[2] + ".rpsgl" for path in files]


def from_dds(data):
    """A .dds as a ring's texture. Any format will do, with or without mipmaps."""
    if data[:4] != b"DDS ":
        raise ImageError("That isn't a DDS file.")
    try:
        picture = images.read(data)
    except ImageError as ex:
        raise ImageError(f"That DDS is damaged, or in a format the editor can't read. {SHAPE}") from ex
    if (picture.width, picture.height) != (WIDTH, SHEET):
        raise ImageError(f"That DDS is {picture.width} × {picture.height}. {SHAPE}")
    if len(picture.copies) < len(SIZES) - 1:
        picture = images.shrunk(images.plain(picture))
    return dxt.converted(picture, "DXT1")


# ── Fonts ──────────────────────────────────────────────────────────────────

def _font_name(data):
    """The full name in a TrueType or OpenType file, or None."""
    try:
        tables, = struct.unpack_from(">H", data, 4)
        start = next(at for tag, _, at, _ in struct.iter_unpack(">4sIII", data[12:12 + 16 * tables]) if tag == b"name")
        count, texts = struct.unpack_from(">HH", data, start + 2)
        for platform, _, _, kind, size, at in struct.iter_unpack(">6H", data[start + 6:start + 6 + 12 * count]):
            if platform == 3 and kind == 4:
                at += start + texts
                return data[at:at + size].decode("utf-16-be").strip() or None
    except (struct.error, StopIteration, UnicodeDecodeError):
        pass
    return None


def fonts(folder=None):
    """The fonts in the `ring fonts` folder."""
    found = []
    try:
        for file in sorted((folder or FONTS).iterdir(), key=lambda file: file.name.lower()):
            if file.suffix.lower() in FONT_KINDS and file.is_file():
                found.append({"file": file.name, "name": _font_name(file.read_bytes()) or file.stem})
    except OSError:
        pass
    return found


def font(name, folder=None):
    """The bytes and the content type of one of them, or None."""
    if not any(one["file"] == name for one in fonts(folder)):
        return None
    file = (folder or FONTS) / name
    return file.read_bytes(), FONT_KINDS[file.suffix.lower()]


# ── The settings a ring was made with ──────────────────────────────────────

class Designs:
    """Keeps them beside the editor's own settings, one file for each ring, so a ring can be changed later."""

    def __init__(self, folder):
        self.folder = folder

    def read(self, number):
        try:
            found = json.loads((self.folder / f"{number}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return found if isinstance(found, dict) else None

    def write(self, number, design):
        if not isinstance(design, dict) or not re.fullmatch(r"[A-Za-z0-9+/=]*", design.get("logo") or ""):
            raise ValueError
        text = json.dumps(design)
        if len(text) > LARGEST_DESIGN:
            raise ValueError
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            (self.folder / f"{number}.json").write_text(text, encoding="utf-8")
        except OSError:
            pass  # only the settings are lost, not the ring
