"""Lists every file of the game that can have textures in it, and swaps any texture in one. For whatever the tabs of
players, teams and arenas don't cover.

.rpsgl     PS3 textures, alone or beside 3D models
.rx2       the same for Xbox 360. Only the first picture can be seen, and none can be changed
.big       the menus' small archives in fe, with .dds pictures or whole .rpsgl files in them
"""

import os
import re
from functools import lru_cache

from . import archives, dxt, images, masks, menuart, rpsgl
from .gamefiles import _Loose
from .images import ImageError
from .player_form import EditError

ENDINGS = (".rpsgl", ".rx2", ".big")
BITS = {"mod": 1, "original": 2}
XBOX = b"\x89RW4xb2"  # how an .rx2 starts
LINK = "."  # between the number of a file in an archive and that of a texture in it
# What the modules that read files call their troubles, for the person.
TROUBLES = {
    "damaged": "This file is damaged, so nothing was changed.",
    "cut short": "This file is damaged, so nothing was changed.",
    "unknown format": "This texture has a format that the editor can't change.",
    "shared pixels": "Other textures in this file use the same picture, so it can't be changed here.",
    "no such texture": "That texture is gone from the file. Press Refresh and try again.",
}


def index(game):
    """[[folder, [[file, which games have it], ...]], ...] The games are the sum of their BITS."""
    found, names = {}, {}  # {folder in lowercase: {file in lowercase: bits}}, and how to write each path
    for kind, place in game.places:
        for folder, files in _walk(place):
            parts = folder.split("/")
            for i, part in enumerate(parts):  # the two games can write a folder's name in different ways
                names.setdefault("/".join(parts[:i + 1]).lower(), part)
            low = folder.lower()
            have = found.setdefault(low, {})
            for file in files:
                key = file.lower()
                names.setdefault(f"{low}/{key}", file)
                have[key] = have.get(key, 0) | BITS[kind]
    answer = []
    for low, files in sorted(found.items()):
        parts = low.split("/")
        folder = "/".join(names["/".join(parts[:i + 1])] for i in range(len(parts)))
        answer.append([folder, [[names[f"{low}/{key}"], bits] for key, bits in sorted(files.items())]])
    return answer


def _walk(place):
    """(folder, the names of its files that can have textures) for every folder of one game."""
    if isinstance(place, _Loose):
        for root, folders, files in os.walk(place.root):
            folder = os.path.relpath(root, place.root).replace(os.sep, "/")
            if folder == ".":
                # Title updates are places of their own, and so are the big archives.
                folders[:] = [name for name in folders if not name.startswith("Title Update")]
                continue
            if files := [name for name in files if _fits(folder, name)]:
                yield folder, files
    else:
        for folder, files in place.folders.items():
            if folder and (files := [name for name in files if _fits(folder, name)]):
                yield folder, files


def _fits(folder, name):
    """Whether a file can have textures. The .big files outside of fe have sounds, practice drills and such."""
    return name.lower().endswith(ENDINGS if folder.lower().split("/")[0] == "fe" else ENDINGS[:2])


def _split(path):
    """(the path without its ending, the ending) of a file in the game. Nothing outside of its folder is one."""
    stem, ending = os.path.splitext(path)
    parts = path.split("/")
    if ending.lower() not in ENDINGS or len(parts) < 2 or re.search(r'[\\:*?"<>|\0]', path) or any(
            not part.strip(". ") for part in parts):
        raise LookupError
    return stem, ending.lower()


def _source(game, path, only=None):
    """(place, folder, name) of a file, or None. `only` is one of the games."""
    stem, ending = _split(path)
    return game._file(stem, (ending,), only)


@lru_cache(maxsize=4)
def _read(place, folder, name, stamp):
    """(the file, {item: (title, materials, kind, width, height)}). Raises ValueError or OSError."""
    data = archives.unpack(place.read(folder, name))
    return data, _items(data, name)


def _open(game, path, only=None):
    """What _read gives, with a text that changes with the file, or None if there is no such file."""
    file = _source(game, path, only)
    if not file:
        return None
    stamp = file[0].stamp(*file[1:])
    return (*_read(*file, stamp), stamp)


def _items(data, name):
    """{item: (title, materials, kind, width, height)} for the textures in a file, in their order."""
    if data[:7] == rpsgl.MAGIC:
        return {str(t.index): (t.name, sorted({name for name, _ in t.uses if name}, key=str.lower), t.kind, t.width, t.height)
                for t in rpsgl.textures(data)}
    if data[:7] == XBOX:
        one = images.read(data)
        return {"0": (os.path.splitext(name)[0], [], one.kind, one.width, one.height)}
    if data[:4] != b"BIGF":
        return {}
    found = {}
    for number, (inside, title) in enumerate(menuart.files(data)):
        try:
            if inside[:7] == rpsgl.MAGIC:
                found.update({f"{number}{LINK}{item}": about for item, about in _items(inside, title).items()})
            elif inside[:4] in (b"DDS ", b"XPR2"):
                one = images.read(inside)
                found[str(number)] = (os.path.splitext(title)[0].rpartition("/")[2], [], one.kind, one.width, one.height)
        except ImageError:
            found[str(number)] = (title, [], None, 0, 0)
    return found


def _texture(data, item, widest=None):
    """One texture of a file with its smaller copies."""
    first, _, rest = item.partition(LINK)
    if data[:4] == b"BIGF":
        inside = menuart.files(data)[int(first)][0]
        return _texture(inside, rest, widest) if rest else images.read(inside)
    return rpsgl.picture(data, int(first), widest) if data[:7] == rpsgl.MAGIC else images.read(data)


def _is_ps3(data):
    """Whether the textures in a file can be changed. An archive can if none of its pictures are from Xbox 360."""
    if data[:4] == b"BIGF":
        return not any(inside[:4] == b"XPR2" or inside[:7] == XBOX for inside, _ in menuart.files(data))
    return data[:7] == rpsgl.MAGIC


def page(game, path, only=None):
    """What is in a file. With `only`, the one that game has, and not the mod's."""
    file = _source(game, path, only)
    if not file:
        raise EditError(f"{path} isn't there any more. Press Refresh.")
    answer = {"path": path, "from": next(kind for kind, place in game.places if place is file[0]),
              "inMod": bool(_source(game, path, "mod")), "mod": bool(game.roots.get("mod")), "textures": [],
              "ps3": True, "damaged": False}
    try:
        data, items, _ = _open(game, path, only)
        answer["ps3"] = _is_ps3(data)
    except (OSError, ValueError, IndexError):
        return {**answer, "damaged": True}
    answer["textures"] = [{"item": item, "name": name, "materials": materials, "kind": kind, "width": width, "height": height}
                          for item, (name, materials, kind, width, height) in items.items()]
    return answer


def stamp(game, path, only=None):
    """Text that changes when a file does, or None if there is none."""
    try:
        file = _source(game, path, only)
        return file and file[0].stamp(*file[1:])
    except OSError:
        return None


def png(game, path, item, only=None, widest=256, solid=False):
    """A picture of a texture, or None. `solid` ignores alpha, which is shine in many textures."""
    try:
        data, items, _ = _open(game, path, only)
        if item not in items:
            return None
        picture = _texture(data, item, widest)
        while picture.copies and max(picture.width, picture.height) > widest:
            copies = picture.copies
            picture = copies[0]
            picture.copies = copies[1:]
        return images.png(images.rows(picture, alpha=not solid))
    except (OSError, ValueError, IndexError, TypeError):
        return None


def export(game, path, item, only=None):
    """(the whole texture as a .dds, a name for it)"""
    try:
        data, items, _ = _open(game, path, only)
        name = items[item][0] or "_".join([os.path.splitext(path)[0].rpartition("/")[2], item, *items[item][1][:1]])
        return masks.to_dds(_texture(data, item)), re.sub(r"[^\w.-]", "_", name) + ".dds"
    except (OSError, ValueError, LookupError, TypeError) as ex:
        raise EditError("That texture can't be read. Press Refresh and try again.") from ex


def put(game, path, item, dds):
    """Puts a .dds in the mod in place of a texture. A file that only the original game has is copied first.
    Returns (path, whether the mod had the file, what the person should know or None)."""
    stem, ending = _split(path)
    if dds[:4] != b"DDS ":
        raise ImageError("That isn't a DDS file.")
    try:
        new = images.read(dds)
    except ImageError as ex:
        raise ImageError(f"That DDS is damaged, or in a format the game doesn't use. {rpsgl.SHAPE}") from ex
    notes = []

    def change(old):
        if not old or item not in _items(old, path):
            raise EditError("That texture is gone from the file. Press Refresh and try again.")
        if not _is_ps3(old):
            raise EditError("Textures can only be imported into PS3 files, and this is an Xbox 360 file.")
        return _replaced(old, item, new, dds, notes)
    try:
        target, replaced = game.write_texture(stem, change, ending)
    except ImageError as ex:
        raise ImageError(TROUBLES.get(str(ex), str(ex))) from ex
    return target, replaced, " ".join(notes) or None


def _replaced(data, item, new, dds, notes):
    """A file with another picture for one of its textures."""
    first, _, rest = item.partition(LINK)
    if data[:4] == b"BIGF":
        inside = menuart.files(data)[int(first)][0]
        if rest:
            return menuart.put_file(data, int(first), _replaced(inside, rest, new, dds, notes))
        old = images.read(inside)
        if (new.width, new.height) != (old.width, old.height):
            raise ImageError(f"That DDS is {new.width} × {new.height}. Pictures of the menus have to keep their size, "
                             f"which is {old.width} × {old.height} here.")
        notes += filter(None, [dxt.note(dds, old.kind)])
        made = dxt.converted(new, old.kind)
        if not old.copies:
            made = images.Texture(made.kind, made.width, made.height, made.pixels)
        elif len(made.copies) < len(old.copies):
            raise ImageError("That DDS has no mipmaps, or only some, and the picture it replaces has them. Save it with all mipmaps.")
        else:
            made.copies = made.copies[:len(old.copies)]
        fresh = masks.to_dds(made)
        # The game's own header can differ in bytes that programs may use as they like. It stays if it still fits.
        kept = images.read(inside[:menuart.HEADER] + fresh[menuart.HEADER:])
        if (kept.kind, kept.pixels, len(kept.copies)) == (made.kind, made.pixels, len(made.copies)):
            fresh = inside[:menuart.HEADER] + fresh[menuart.HEADER:]
        return menuart.put_file(data, int(first), fresh)
    old = next(t for t in rpsgl.textures(data) if t.index == int(first))
    if old.kind is None:
        raise ImageError("unknown format")
    notes += filter(None, [dxt.note(dds, old.kind)])
    if new.kind == "DXT1" and old.kind in ("DXT3", "DXT5"):
        notes.append("The old one can be partly see-through, but a DXT1 picture has no such parts.")
    if new.width * old.height != new.height * old.width:
        notes.append(f"The old one was {old.width} × {old.height}, so this one will look stretched unless it was made for that.")
    return rpsgl.replace(data, old.index, dxt.converted(new, old.kind))
