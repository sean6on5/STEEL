"""Finds the textures of an arena, and says in plain words what each is.

An arena's building and scoreboard go by its art number, and everything a home team brings, such as the center logo, by
numbers of the team. So arenas can share files, and an arena with two home teams can have two center logos.
"""

import re
from functools import lru_cache

from . import fields as f
from . import archives, dxt, images, rpsgl
from .player_form import EditError

# Each kind of file: where it is, its title, and what decides its number: a column of the arena or of its home teams.
FILES = {
    "center": ("rendering/icesurface/centerlogo_{}_cm", "Center ice logo", f.TEAMS, "lOnr"),
    "line": ("rendering/icesurface/ice_cline_{}_cm", "Center line", f.ARENAS, "bEYE"),
    "reflection": ("rendering/icesurface/icesurface_{}_bm", "Ice from above", f.ARENAS, "nyDr"),
    "screens": ("rendering/jumbotron/texlib_{}", "Scoreboard screens", f.ARENAS, "hDRl"),
    "tunnel": ("rendering/tunnel/texlib_{}", "Tunnel to the ice", f.TEAMS, "StZX"),
    "spotlight": ("rendering/spotlight/texlib_{}", "Spotlight", f.TEAMS, "TTmQ"),
    "banner": ("rendering/banner/banner_{}_cm", "Championship banner", f.TEAMS, "lOnr"),
    "building": ("rendering/stadium/stadium_{}_container_0", "Building", f.ARENAS, "hDRl"),
}
PS3, XBOX = (".rpsgl",), (".rx2",)
WIDEST = 256  # for the pictures on the page

# What the materials of a building are, by words in their names. The first that fits counts.
SHADOWS = "Baked light and shadow"
PARTS = [
    ("Banners and signs", "Banners", r"banner|_ban\d*$|_ban_|flags|champs|cloth_ric|cloth_ad_team"),
    ("Banners and signs", "Ads on the boards", r"^boardad|adsonly"),
    ("Banners and signs", "Ads on the benches", r"^benchad|bench_ad"),
    ("Banners and signs", "Ad boards in the stands", r"^adbd|powerring|^glassambient_ads"),
    ("Banners and signs", "Signs and cloth", r"cloth_ad|^cloth_(?!timekeeper)|_signs|logo"),
    ("Scoreboard", "Scoreboard letters and digits", r"jumbotronstats|digits|_labels"),
    ("Scoreboard", "Scoreboard", r"jumbo"),
    ("Boards, glass and benches", "Ice from far away", r"ice_lod"),
    ("Boards, glass and benches", "Boards from far away", r"lod_boards"),
    ("Boards, glass and benches", "Glass", r"^rinkglass"),
    ("Boards, glass and benches", "Timekeeper", r"timekeeper_headbody"),
    ("Boards, glass and benches", "Timekeeper's desk", r"timekeeper"),
    ("Boards, glass and benches", "Boards and benches", r"boards|bench|plasticrbk|goal_light|structure|plasticambient|clothambient"),
    ("Stands and building", "Luxury boxes", r"luxury|vip"),
    ("Stands and building", "Seats and stairs", r"seat|stair"),
    ("Stands and building", "Roof", r"roof|beam|girder"),
    ("Stands and building", "Tunnels and exits", r"tunnel|exit|zam|door"),
    ("Stands and building", "Walls and other parts", r""),
]
GROUPS = [*dict.fromkeys(group for group, _, _ in PARTS), SHADOWS]


def _about(texture):
    """(group, label, the materials that use it) for one texture of a building."""
    uses = {(name, there) for name, there in texture.uses if there != "ambientTexture"}
    # Ads on the boards have the boards behind them as a second picture, which isn't an ad.
    uses = {(name, there) for name, there in uses if there != "map2"} or uses
    materials = sorted({name for name, _ in uses or texture.uses if name}, key=str.lower)
    if texture.uses and not uses:
        return SHADOWS, "Light and shadow", materials
    for group, label, words in PARTS:
        if any(re.search(words, name.lower()) for name in materials or [""]):
            shine = uses and all("spec" in there.lower() for _, there in uses)
            return group, f"{label} (shine)" if shine else label, materials
    raise AssertionError("the last part fits everything")


@lru_cache(maxsize=4)
def _read(place, folder, name, stamp):
    """(the file, its textures). A building has 40 pictures on the page, so the last few files are kept."""
    data = archives.unpack(place.read(folder, name))
    return data, {texture.index: texture for texture in rpsgl.textures(data)}


def _open(game, path):
    """(the file, its textures, a text that changes with it), or None if neither game has it. Raises ValueError or
    OSError for one that can't be read."""
    file = game._file(path, PS3)
    if not file:
        return None
    stamp = file[0].stamp(*file[1:])
    return (*_read(*file, stamp), stamp)


def _path(kind, number):
    return FILES[kind][0].format(number)


def page(roster, game, arena):
    """Every texture file of an arena, with what is in it and who else has it."""
    records = {f.ARENAS: roster._records(f.ARENAS), f.TEAMS: roster._records(f.TEAMS)}
    names = {f.ARENAS: {a["id"]: a["name"] for a in roster.arenas}, f.TEAMS: {t["id"]: t["name"] for t in roster.teams}}
    if arena not in names[f.ARENAS]:
        raise LookupError
    files = []
    for kind, (_, title, table, column) in FILES.items():
        owner = "vfEq" if table == f.ARENAS else "buDa"
        numbers = {}  # {number: names of the home teams, in their order}
        for record in records[table]:
            if record.get_int(owner) == arena and (number := record.get_int(column)) is not None:
                numbers.setdefault(number, []).append(names[table][record.get_int("vfEq")])
        for number, mine in numbers.items():
            others = [names[table][r.get_int("vfEq")] for r in records[table]
                      if r.get_int(column) == number and r.get_int(owner) != arena]
            files.append({"kind": kind, "number": number, "title": title, "file": f"{_path(kind, number)}.rpsgl",
                          "teams": mine if table == f.TEAMS else [], "others": others, **_contents(game, kind, number)})
    return {"files": files, "groups": GROUPS, "ready": bool(game), "mod": bool(game.roots.get("mod"))}


def _contents(game, kind, number):
    path = _path(kind, number)
    file = game._file(path, PS3)
    if not file:
        return {"from": None, "xbox": bool(game._file(path, XBOX)), "new": kind in ("center", "line", "reflection", "spotlight", "banner"),
                "textures": []}
    try:
        _, textures, _ = _open(game, path)
    except (OSError, ValueError):
        return {"from": "damaged", "textures": []}
    found = []
    for i, texture in enumerate(textures.values(), 1):
        group, label, materials = None, "", []
        if kind == "building":
            group, label, materials = _about(texture)
        elif kind == "screens":
            label = f"Screen {i}"
        elif kind == "tunnel":
            label = next((word.title() for word in ("doors", "tarp", "walls") if word in texture.name), texture.name)
        found.append({"index": texture.index, "group": group, "label": label, "materials": materials,
                      "kind": texture.kind, "width": texture.width, "height": texture.height})
    return {"from": "mod" if game._is_mod(file) else "original", "textures": found}


def look(game, kind, number):
    """Text that changes when a file does, or None if there is none."""
    file = game._file(_path(kind, number), PS3)
    try:
        return file and file[0].stamp(*file[1:])
    except OSError:
        return None


def png(game, kind, number, index):
    """A small picture of a texture, or None."""
    try:
        found = _open(game, _path(kind, number))
        return images.png(images.rows(rpsgl.picture(found[0], index, WIDEST))) if found else None
    except (OSError, ValueError):
        return None


def export(game, kind, number, index):
    """(a name for the .dds, the whole texture)"""
    path = _path(kind, number)
    try:
        found = _open(game, path)
        if found and index in found[1]:
            texture = found[1][index]
            name = texture.name or "_".join([path.rpartition("/")[2].removesuffix("_container_0"), str(index), *_about(texture)[2][:1]])
            return re.sub(r"[^\w.-]", "_", name) + ".dds", rpsgl.picture(found[0], index)
    except (OSError, ValueError):
        pass
    raise EditError("That texture can't be read. Reload the window and try again.")


def put(game, kind, number, index, dds):
    """Puts a .dds in the mod in place of a texture. Without an index it makes a new file.
    Returns (path, whether the mod had the file, what the person should know or None)."""
    path = _path(kind, number)
    if dds[:4] != b"DDS ":
        raise images.ImageError("That isn't a DDS file.")
    try:
        new = images.read(dds)
    except images.ImageError as ex:
        raise images.ImageError(f"That DDS is damaged, or in a format the game doesn't use. {rpsgl.SHAPE}") from ex
    notes = []

    def fitted(wanted):
        """The new picture in the format of the old one."""
        if text := dxt.note(dds, wanted):
            notes.append(text)
        if new.kind == "DXT1" and wanted in ("DXT3", "DXT5"):
            notes.append("The old one can be partly see-through, but a DXT1 picture has no such parts.")
        return dxt.converted(new, wanted)

    def change(old):
        if index is None:
            if old is not None:
                raise EditError("Your game files have that texture by now. Reload the window and try again.")
            like = _sibling(game, kind)
            wanted = next((t.kind for t in rpsgl.textures(like) if t.kind in images.BLOCKS), None) if like else None
            return rpsgl.single(path.rpartition("/")[2], fitted(wanted or (new.kind if new.kind in images.BLOCKS else "DXT5")), like)
        texture = next((t for t in rpsgl.textures(old or b"") if t.index == index), None)
        if texture is None:
            raise EditError("That texture is gone from the file. Reload the window and try again.")
        if new.width * texture.height != new.height * texture.width:
            notes.append(f"The old one was {texture.width} × {texture.height}, so this one will look stretched unless it was made for that.")
        return rpsgl.replace(old, index, fitted(texture.kind or new.kind))

    target, replaced = game.write_texture(path, change)
    return target, replaced, " ".join(notes) or None


def _sibling(game, kind):
    """Another file of the same kind, for a new one to be like."""
    folder, _, name = FILES[kind][0].rpartition("/")
    shape = re.compile(re.escape(name).replace(r"\{\}", r"\d+") + re.escape(PS3[0]))
    for _, place in reversed(game.places):
        for file in sorted(filter(shape.fullmatch, place.list(folder))):
            data = game.bytes_of((place, folder, file))
            if data and data[:7] == rpsgl.MAGIC:
                return data
    return None
