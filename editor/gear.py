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
from pathlib import Path

from . import archives, images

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


def texture(kind, number, home=HOME):
    """The texture for one stick or skate as the game stores it, or None."""
    if kind not in ("stick", "skate") or not number.isdecimal():
        return None
    try:
        return images.read(archives.unpack((home / kind / f"texlib_{int(number)}.rpsgl").read_bytes()))
    except (OSError, ValueError, IndexError, struct.error):
        return None
