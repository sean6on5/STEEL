"""Item lists, pictures and textures from the folders that sit beside the editor.

csv/            the lists STEEL uses, such as stick.csv
audio.txt       names the announcer says in full, as "11799 - Aagaard, Mikkel"
audiocustom.txt last names only, as "30004 - Abbott"
createplayer/   pictures exported from the game, such as createplayer/head/head60000.png
createplayer/named player heads/
                face textures of real players, such as head_1082.png, named in head.txt
stick/, skate/  game textures, such as stick/texlib_61.rpsgl
"""

import csv
import re
import struct
import zlib
from pathlib import Path

HOME = Path(__file__).resolve().parent.parent

# Used when a list has no name for a number the game has.
# Tape and tint names are from Puck's NHL Modding Studio (MIT).
FALLBACK = {
    "sticktape": ["Black", "White", "Blue", "Red", "Yellow", "Green", "Orange", "Light Blue", "Pink", "Purple"],
    "visortint": ["None", "Dark", "Yellow", "Orange", "Green", "Light Blue", "Blue", "Red", "Purple", "Pink",
                  "White", "Sky", "Sunburst", "Aqua", "Haze"],
}
FACES = "named player heads"
# Create-a-player heads have numbers from here up. They have proper portraits in createplayer/head.
CREATED_HEADS = 30000
FORMATS = {0x83F1: ("DXT1", 8), 0x83F2: ("DXT3", 16), 0x83F3: ("DXT5", 16)}
RECORD = b"\x00\x01\x00\x30"
MAX_TEXTURE = 64 * 1024 * 1024


def _year(text):
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def _text(path):
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _names(path):
    """Lines such as "11799 - Aagaard, Mikkel", as (number, last, first)."""
    for line in _text(path).splitlines():
        if m := re.fullmatch(r"\s*(\d+)\s*-\s*(.+?)\s*", line):
            last, _, first = m.group(2).partition(",")
            yield int(m.group(1)), last.strip(), first.strip()


def audio(home=HOME):
    """Recorded names: value, last and, where the first name is part of it, first."""
    short = {}
    for value, last, _ in _names(home / "audiocustom.txt"):
        short.setdefault(value, {"value": value, "last": last, "first": ""})
    full = []
    for value, last, first in _names(home / "audio.txt"):
        # audio.txt also lists some of the last-name recordings, under a player who uses them.
        if value not in short:
            full.append({"value": value, "last": last, "first": first})
    return full + list(short.values())


def items(name, home=HOME):
    """Options from csv/<name>.csv: value, label and, where the list has them, brand and years."""
    found = {}
    for row in csv.DictReader(_text(home / "csv" / f"{name}.csv").splitlines()):
        value = _year(row.get("ID"))
        if value is None:
            continue
        # Names with a comma that nobody quoted spill into extra columns.
        label = " ".join(", ".join([row.get("Name") or "", *(row.get(None) or [])]).split())
        item = {"value": value, "label": label or f"Item {value}"}
        if row.get("Brand"):
            item["brand"] = row["Brand"].strip()
        if _year(row.get("MinYear")):
            item["from"] = _year(row["MinYear"])
            item["to"] = _year(row.get("MaxYear")) or item["from"]
        found[value] = item
    for value, label in enumerate(FALLBACK.get(name, [])):
        found.setdefault(value, {"value": value, "label": label})
    return [found[value] for value in sorted(found)]


def faces(home=HOME):
    """Files with the real players' faces, by head number."""
    folder = home / "createplayer" / FACES
    found = {}
    for path in folder.iterdir() if folder.is_dir() else []:
        m = re.fullmatch(r"head_(\d+)\.png", path.name, re.I)
        if m and int(m.group(1)) < CREATED_HEADS:
            found[int(m.group(1))] = path
    return found


def face_names(home=HOME):
    """Whose face each number is, from head.txt: {1082: "Sidney Crosby"}."""
    return {number: " ".join(filter(None, (first, last)))
            for number, last, first in _names(home / "createplayer" / FACES / "head.txt")}


def pictures(home=HOME):
    """Which numbers have a picture, for each folder in createplayer."""
    found = {}
    folder = home / "createplayer"
    for kind in sorted(folder.iterdir()) if folder.is_dir() else []:
        if kind.is_dir() and kind.name.isalpha():
            pattern = re.compile(re.escape(kind.name) + r"(\d+)\.png", re.I)
            found[kind.name.lower()] = sorted(
                int(m.group(1)) for m in map(pattern.fullmatch, (p.name for p in kind.iterdir())) if m)
    if real := faces(home):
        found["head"] = sorted({*found.get("head", []), *real})
    return found


def picture(kind, number, home=HOME):
    """PNG bytes, or None. Both parts are checked, so a request can't reach other files."""
    if not kind.isalpha() or not number.isdecimal():
        return None
    path = home / "createplayer" / kind / f"{kind}{int(number)}.png"
    if kind == "head":
        # A few low numbers are in both folders. The face is the one the game uses for the number.
        path = faces(home).get(int(number), path)
    try:
        return path.read_bytes()
    except OSError:
        return None


def textures(home=HOME):
    return {kind: sorted(int(m.group(1)) for p in (home / kind).glob("texlib_*.rpsgl")
                         if (m := re.fullmatch(r"texlib_(\d+)\.rpsgl", p.name)))
            for kind in ("stick", "skate")}


def _unpack(data):
    """Undoes the game's chunkzip compression."""
    if data[:8] != b"chunkzip":
        return data
    first, second = struct.unpack_from(">II", data, 8)
    aligned = first <= 2
    if aligned:
        size, _, chunks = struct.unpack_from(">III", data, 12)
        offset = 40
    else:
        size, chunks, offset = first, -(-first // second), 16
    if size > MAX_TEXTURE:
        raise ValueError("too big")
    out = bytearray()
    for _ in range(chunks):
        while aligned and offset % 16 != 8:
            offset += 8
        length, = struct.unpack_from(">I", data, offset)
        offset += 8 if aligned else 4
        chunk = data[offset:offset + length]
        offset += length
        try:
            out += zlib.decompressobj(-15).decompress(chunk, MAX_TEXTURE)
        except zlib.error:
            out += zlib.decompressobj().decompress(chunk, MAX_TEXTURE)
    return bytes(out[:size])


def _first_texture(data):
    """(format, width, height, pixels) of the first texture in a texlib file."""
    start = 0x3A0
    if data[start:start + 4] != RECORD:
        start = next((i for i in range(0x100, min(len(data), 0x2000), 4) if data[i:i + 4] == RECORD), None)
    if start is None:
        return None
    gpu = struct.unpack_from(">I", data, 0x44)[0] if data[:4] == b"\x89RW4" else 0x500
    before = 0
    while data[start:start + 4] == RECORD and start + 0x30 <= len(data):
        description = struct.unpack_from(">I", data, start + 4)[0] + 0x18
        end, = struct.unpack_from(">I", data, start + 0x1C)
        if description + 0x20 <= len(data):
            code, = struct.unpack_from(">H", data, description + 0x0A)
            width, height = struct.unpack_from(">HH", data, description + 0x18)
            if code in FORMATS and 0 < width <= 4096 and 0 < height <= 4096:
                name, block = FORMATS[code]
                size = -(-width // 4) * -(-height // 4) * block
                # Some files list sizes that only make sense from the header's own offset.
                offset = before + (gpu if end - before < size // 4 else 0x500)
                pixels = data[offset:offset + size]
                if len(pixels) == size:
                    return name, width, height, pixels
        before = end
        start += 0x30
    return None


def texture(kind, number, home=HOME):
    """The texture for one stick or skate, still DXT-compressed. The page decodes it."""
    if kind not in ("stick", "skate") or not number.isdecimal():
        return None
    try:
        return _first_texture(_unpack((home / kind / f"texlib_{int(number)}.rpsgl").read_bytes()))
    except (OSError, ValueError, struct.error, zlib.error):
        return None
