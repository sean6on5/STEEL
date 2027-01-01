"""The pictures of a team's logo, its crowd, and its jerseys, pants, socks and helmet logos, to import and export as .dds.

A logo goes by the team's art ID, and so do the clothes and props of the crowd at its home games. A uniform goes by three numbers: the cut, the art ID and the variant of the jersey.
"""

import re
from collections import namedtuple

from . import dxt, images, masks, menuart, rpsgl
from .gamefiles import ART, JERSEY, FolderError
from .images import ImageError

# `path` has {0}, {1} and {2} for the numbers. `texture` finds the texture in files that have several.
Slot = namedtuple("Slot", "title path texture see_through", defaults=(None, True))
LOGO, UNIFORM, CROWD = "logo", "uniform", "crowd"
# The game only looks for the crowd of art IDs below this, and dresses everyone else's in the generic one.
OWN_CROWDS, GENERIC_CROWD = 30, 998
_JERSEY, _PANTS, _HELMET = ("rendering/jersey/texlib_{0}_{1}_{2}", "rendering/pant/texlib_{0}_{1}_{2}",
                            "rendering/logo/texlib_{1}_{0}_{2}")
SLOTS = {
    LOGO: {
        "logomain": Slot("Main logo", f"{ART}/teamlogos/t{{0}}"),
        "logowide": Slot("Wide logo", f"{ART}/teamlogoswide/w{{0}}"),
        "logosmall": Slot("Small logo", f"{ART}/teamlogossmall/s{{0}}"),
        "logocalendar": Slot("Calendar logo", f"{ART}/teamlogoscalendar/c{{0}}"),
        "logodynasty": Slot("Dynasty logo", f"{ART}/teamlogosdynasty/d{{0}}"),
        "logoreflection": Slot("Logo with reflection", f"{ART}/teamlogosreflection/r{{0}}"),
        "logosocial": Slot("Social media logo", f"{ART}/twittericonsteam/t{{0}}"),
    },
    UNIFORM: {
        "uniformmenu": Slot("Menu picture", JERSEY.replace("{}_{}_{}", "{0}_{1}_{2}")),
        "uniformjersey": Slot("Jersey", _JERSEY, r"jersey_\d+_\d+_\d+_cm", False),
        "uniformjerseyfolds": Slot("Jersey folds (nm)", _JERSEY, r"jersey_\d+_\d+_\d+_0_nm", False),
        "uniformjerseyshine": Slot("Jersey shine (sm)", _JERSEY, r"jersey_\d+_\d+_\d+_sm", False),
        "uniformfont": Slot("Numbers and letters", _JERSEY, r"font_\d+_\d+_\d+_cm"),
        "uniformfontfolds": Slot("Numbers folds (nm)", _JERSEY, r"font_\d+_\d+_\d+_nm", False),
        "uniformfontshine": Slot("Numbers shine (sm)", _JERSEY, r"font_\d+_\d+_\d+_sm", False),
        "uniformplaces": Slot("Name map", "rendering/jersey/name_{0}_{1}_{2}_cm", r"name_\d+_\d+_\d+_cm"),
        "uniformpants": Slot("Pants", _PANTS, r"pant_\d+_\d+_\d+_cm", False),
        "uniformpantsfolds": Slot("Pants folds (nm)", _PANTS, r"pant_\d+_\d+_\d+_nm", False),
        "uniformpantsshine": Slot("Pants shine (sm)", _PANTS, r"pant_\d+_\d+_\d+_sm", False),
        "uniformsocks": Slot("Socks", "rendering/sock/sock_{0}_{1}_{2}_cm", r"sock_\d+_\d+_\d+_cm", False),
        "uniformhelmet": Slot("Helmet logo", _HELMET, r"logo_\d+_\d+_\d+_0"),
        "uniformhelmetb": Slot("Helmet logo 2", _HELMET, r"logo_\d+_\d+_\d+_1"),
        "uniformhelmetc": Slot("Helmet logo 3", _HELMET, r"logo_\d+_\d+_\d+_2"),
    },
    CROWD: {
        "crowdclothes": Slot("Clothes", "rendering/crowd/team_{0}_0_cm", r"team_\d+_0_cm", False),
        "crowdjerseys": Slot("Clothes, all in jerseys", "rendering/crowd/team_{0}_1_cm", r"team_\d+_1_cm", False),
        "crowdprops": Slot("Caps, towels and foam fingers", "rendering/crowd/prop_team_0_{0}_cm", r"prop_team_0_\d+_cm", False),
        "crowdoutdoor": Slot("Outdoor game hats and scarves", "rendering/crowd/prop_team_1_{0}_cm", r"prop_team_1_\d+_cm", False),
    },
}
ALL = {key: slot for slots in SLOTS.values() for key, slot in slots.items()}
NUMBERS = {LOGO: 1, UNIFORM: 3, CROWD: 1}
SIZES = "Save it with a width and height that are powers of two, with mipmaps."


def find(key, numbers):
    """The slot, if it exists and goes by this many numbers."""
    slot = ALL.get(key)
    if not slot or len(numbers) != next(NUMBERS[what] for what, slots in SLOTS.items() if key in slots):
        raise LookupError
    return slot


def _texture(slot, data):
    """The slot's texture in a file, or None if the file doesn't have it."""
    return next((t for t in rpsgl.textures(data) if re.fullmatch(slot.texture, t.name) and t.kind), None)


def _read(slot, data, widest=None):
    if not slot.texture:
        return menuart.picture(data)
    texture = _texture(slot, data)
    return rpsgl.picture(data, texture.index, widest) if texture else None


def _shown(path):
    """A path as the person sees it: the folder and the file, as jerseys and pants have files with the same name."""
    return "/".join(path.split("/")[-2:]) + (".rpsgl" if path.startswith("rendering/") else ".big")


def about(game, what, numbers):
    """What there is for each slot of a logo or uniform."""
    if len(numbers) != NUMBERS.get(what):
        raise LookupError
    files, found = {}, []
    for key, slot in SLOTS[what].items():
        path = slot.path.format(*numbers)
        if path not in files:
            source = game.texture_file(path)
            files[path] = (source and source[0], source and game.bytes_of(source[1]))
        kind, data = files[path]
        one = {"key": key, "title": slot.title, "file": _shown(path), "from": None}
        if data:
            try:
                if slot.texture:
                    if texture := _texture(slot, data):
                        one.update({"from": kind, "width": texture.width, "height": texture.height, "kind": texture.kind})
                else:
                    old = menuart.picture(data)
                    one.update({"from": kind, "width": old.width, "height": old.height, "kind": "BGRA"})
            except ImageError:
                pass
        # A file that is there without this picture in it can't get one.
        found.append({**one, "importable": bool(one["from"]) or not kind})
    return found


def crowds(game):
    """{art ID: the keys of the crowd textures there are for it}"""
    found = {}
    for key, slot in SLOTS[CROWD].items():
        for art, in game.numbers(_pattern(slot)[0]):
            found.setdefault(art, []).append(key)
    return found


def kind(game, key, numbers):
    """The format of a slot's picture."""
    data = game.bytes_of(game.texture_file(find(key, numbers).path.format(*numbers))[1])
    return _texture(ALL[key], data).kind if ALL[key].texture else "BGRA"


def stamp(game, key, numbers):
    """Text that changes when the file behind a picture does, or None if there is none."""
    source = game.texture_file(find(key, numbers).path.format(*numbers))
    if not source:
        return None
    place, folder, name = source[1]
    try:
        return f"{key}|{place.stamp(folder, name)}"
    except OSError:
        return None


def png(game, key, numbers, widest=256):
    slot = find(key, numbers)
    source = game.texture_file(slot.path.format(*numbers))
    data = source and game.bytes_of(source[1])
    try:
        picture = data and _read(slot, data, widest)
        return images.png(images.rows(picture, alpha=slot.see_through)) if picture else None
    except ImageError:
        return None


def layers(game, key, numbers, widest=2048):
    """A uniform's picture and then its folds, if it has them, for the 3D model. None if the game files don't have it."""
    find(key, numbers)
    found = []
    for part in (key, f"{key}folds"):
        slot = ALL.get(part)
        source = slot and slot.texture and game.texture_file(slot.path.format(*numbers))
        data = source and game.bytes_of(source[1])
        try:
            picture = data and _read(slot, data, widest)
        except ImageError:
            picture = None
        if not picture:
            break
        found.append(picture)
    return found or None


def export(game, key, numbers):
    """The picture as a .dds, and a name for the file."""
    slot = find(key, numbers)
    path = slot.path.format(*numbers)
    source = game.texture_file(path)
    data = source and game.bytes_of(source[1])
    picture = data and _read(slot, data)
    if not picture:
        raise ImageError(f"Your game files have no {slot.title.lower()} for this.")
    name = _texture(slot, data).name if slot.texture else path.rpartition("/")[2]
    return masks.to_dds(picture), f"{name}.dds"


def _pattern(slot):
    """The path with an empty {} for each number, and the order the numbers are in."""
    return re.sub(r"\{\d\}", "{}", slot.path), [int(n) for n in re.findall(r"\{(\d)\}", slot.path)]


def _nearest(game, slot, numbers):
    """The numbers of the file that a new one starts from: one with the same art ID and cut if there is one."""
    pattern, order = _pattern(slot)
    known = [tuple(have[order.index(i)] for i in range(len(order))) for have in game.numbers(pattern)]
    if not known:
        return None
    if len(numbers) == 1:
        return min(known)
    cut, art, variant = numbers
    return min(known, key=lambda have: (have[1] != art, have[0] != cut, abs(have[2] - variant), have))


def _renumbered(slot, data, numbers):
    """A file made for other numbers, with the names of its textures changed to these."""
    if not slot.texture:
        return data
    if len(numbers) == 1:  # the crowd's files have one texture, named like the file
        name = slot.path.format(*numbers).rpartition("/")[2]
        return rpsgl.renamed(data, lambda _: name)
    # The numbers come first in every name, and more can follow them.
    fresh = "_".join(str(numbers[i]) for i in _pattern(slot)[1])
    return rpsgl.renamed(data, lambda name: re.sub(r"^([a-z]+)_\d+_\d+_\d+", rf"\g<1>_{fresh}", name))


def copy(game, key, source, numbers):
    """Copies the whole file that a slot is in, with every texture in it, from another logo or uniform into the mod.
    Returns (path, whether the mod's file was replaced)."""
    slot = find(key, numbers)
    find(key, source)
    if list(source) == list(numbers):
        raise ImageError("That's the same one.")
    file = game.texture_file(slot.path.format(*source))
    data = file and game.bytes_of(file[1])
    if not data:
        raise ImageError(f"Your game files have no {slot.title.lower()} for the one you're copying from.")
    data = _renumbered(slot, data, numbers)
    return game.write_texture(slot.path.format(*numbers), lambda old: data)


def put(game, key, numbers, dds):
    """Imports a .dds into the mod. Returns (path, whether the mod's file was replaced, the name of the file a brand new
    one was made from or None)."""
    slot = find(key, numbers)
    if dds[:4] != b"DDS ":
        raise ImageError("That isn't a DDS file.")
    try:
        new = images.read(dds)
    except ImageError as ex:
        what = "is damaged or incomplete" if str(ex) in ("damaged", "cut short") else "has a format or size this editor doesn't know. Use DXT1, DXT3, DXT5 or uncompressed"
        raise ImageError(f"That DDS {what}.") from ex
    made_from = None

    def change(old):
        nonlocal made_from
        if old is None:
            near = _nearest(game, slot, numbers)
            source = near and game.texture_file(slot.path.format(*near))
            old = source and game.bytes_of(source[1])
            if not old:
                raise ImageError("Neither game folder has a file to start this one from. "
                                 "Choose the folder of the original game first, under Game files.")
            if key not in SLOTS[CROWD]:  # those have nothing else in them
                made_from = slot.path.format(*near).rpartition("/")[2]
            old = _renumbered(slot, old, numbers)
        if not slot.texture:
            return menuart.replace(old, new)
        texture = _texture(slot, old)
        if not texture:
            raise ImageError(f"The file for this has no {slot.title.lower()} in it.")
        _check(new, texture)
        return rpsgl.replace(old, texture.index, dxt.converted(new, texture.kind))
    path, replaced = game.write_texture(slot.path.format(*numbers), change)
    return path, replaced, made_from


def _check(new, old):
    """Uniform and crowd textures can get larger or smaller, but keep their shape."""
    if new.width * old.height != new.height * old.width:
        raise ImageError(f"That DDS is {new.width} × {new.height}, which is another shape than the {old.width} × {old.height} "
                         f"it would replace. {SIZES}")
