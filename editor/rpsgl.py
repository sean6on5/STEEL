"""Lists and swaps the textures in the PS3 game's .rpsgl files, which can hold many, and 3D models beside them.

A file is a header, a list of its parts, and then the pixels and shapes for the graphics chip. A texture is two parts:
its description, which has the format and size, and its pixels. Parts refer to each other by their place in the list, so
pixels can move and change size as long as the list says where they are.
"""

import re
import struct
from collections import namedtuple

from . import archives, images, masks
from .images import BLOCKS, LARGEST, PS3_FORMATS, ImageError
from .images import Texture as Picture

MAGIC = b"\x89RW4ps3"
CODES = {kind: code for code, kind in PS3_FORMATS.items()}
# Kinds of parts.
PIXELS, TEXTURE, SETTINGS, MATERIAL, NAMES = 0x10030, 0x20003, 0xEF0000, 0xEF0001, 0xEC0010
FIRST = 0x158  # where the description is in a file with one texture
STEP = 128  # pixels start at a multiple of this
PLAIN = (0x6007, 0x8035)  # uncompressed, as red, green, blue and alpha. Pictures have blue first.
FLAT = 0xDE1  # a plain texture. The reflections in rendering/enviro have six sides instead.
SHAPE = "Textures need sides of 4 to 4096 that are powers of two, such as 512 × 1024, in DXT1, DXT3 or DXT5 (BC1, BC2 or BC3), with all mipmaps."

Part = namedtuple("Part", "start size kind")
# `index` is the place in the list of parts. `uses` is {(the material's name, what it is there)} in a 3D model.
Texture = namedtuple("Texture", "index name kind width height copies uses")


def _parts(data):
    if data[:7] != MAGIC:
        raise ImageError("not a PS3 texture file")
    count, = struct.unpack_from(">I", data, 0x20)
    at, = struct.unpack_from(">I", data, 0x30)
    if at + count * 24 > len(data):
        raise ImageError("damaged")
    return [Part(start, size, kind) for start, _, size, _, _, kind in struct.iter_unpack(">6I", data[at:at + count * 24])]


def _text(data, at):
    return data[at:data.index(b"\0", at)].decode("latin-1")


def _names(data, parts):
    """{index: name}"""
    found = {}
    for part in parts:
        if part.kind == NAMES:
            count, = struct.unpack_from(">I", data, part.start)
            if count >> 16:  # files with 3D models have a number before it
                count &= 0xFFFF
            for text, _, index in struct.iter_unpack(">3I", data[part.start + 8:part.start + 8 + count * 12]):
                found[index] = _text(data, text)
    return found


def _uses(data, parts, names):
    """{index of a texture: {(material, setting)}}"""
    found = {}
    for i, part in enumerate(parts):
        if part.kind != MATERIAL:
            continue
        settings = parts[struct.unpack_from(">I", data, part.start + 4)[0]]
        if settings.kind != SETTINGS:
            continue
        count = data[settings.start + 8]
        # The settings' names, a text that is always empty, and their types, in the byte order of a PC.
        texts = struct.unpack_from(f"<{3 * count}I", data, settings.start + 16 + 4 * count)
        values = struct.unpack_from(f">{count}I", data, part.start + 16)
        material = re.sub(r"_Clone_\d+$", "", names.get(i + 1, ""))
        for name, kind, value in zip(texts, texts[2 * count:], values):
            if _text(data, kind).startswith("sampler"):
                found.setdefault(struct.unpack_from(">I", data, value)[0], set()).add((material, _text(data, name)))
    return found


def _described(data, part):
    """(index of the pixels, kind, width, height, how many sizes). The kind is None for what we can't read."""
    pixels, = struct.unpack_from(">I", data, part.start)
    shape, code = struct.unpack_from(">II", data, part.start + 0x1C)
    order, = struct.unpack_from(">I", data, part.start + 0x28)
    width, height, copies = struct.unpack_from(">HHB", data, part.start + 0x30)
    kind = "BGRA" if (code, order) == PLAIN else PS3_FORMATS.get(code)
    return pixels, kind if shape == FLAT else None, width, height, copies


def _turned(pixels):
    """Uncompressed pixels with red and blue the other way round."""
    out = bytearray(pixels)
    out[0::4], out[2::4] = out[2::4], out[0::4]
    return bytes(out)


def _checked(work):
    """Files can be damaged in any way, so any trouble reading one means that."""
    def run(*args, **options):
        try:
            return work(*args, **options)
        except (struct.error, IndexError, ValueError) as ex:
            raise ex if isinstance(ex, ImageError) else ImageError("damaged") from ex
    return run


@_checked
def textures(data):
    """Every texture in a file, in its order."""
    parts = _parts(data)
    names = _names(data, parts)
    uses = _uses(data, parts, names)
    found = []
    for i, part in enumerate(parts):
        if part.kind == TEXTURE:
            _, kind, width, height, copies = _described(data, part)
            found.append(Texture(i, names.get(i, "").removesuffix(".Raster"), kind, width, height, copies, uses.get(i, set())))
    return found


def _find(data, index):
    parts = _parts(data)
    if not 0 <= index < len(parts) or parts[index].kind != TEXTURE:
        raise ImageError("no such texture")
    pixels, *about = _described(data, parts[index])
    if parts[pixels].kind != PIXELS:
        raise ImageError("damaged")
    return parts, parts[index], pixels, about


@_checked
def picture(data, index, widest=None):
    """One texture, with its smaller copies. With `widest`, a smaller copy no wider or higher than that, if it has one."""
    parts, _, pixels, (kind, width, height, copies) = _find(data, index)
    if kind is None:
        raise ImageError("unknown format")
    base, = struct.unpack_from(">I", data, 0x44)
    levels, at = [], base + parts[pixels].start
    for _ in range(max(1, copies)):
        size = Picture.size(kind, width, height)
        stored = data[at:at + size]
        levels.append(Picture(kind, width, height, _turned(stored) if kind == "BGRA" else stored))
        if width == height == 1:
            break
        at, width, height = at + size, max(1, width // 2), max(1, height // 2)
    if widest:
        while len(levels) > 1 and max(levels[0].width, levels[0].height) > widest:
            del levels[0]
    levels[0].copies = levels[1:]
    return levels[0]


def _check_sides(new):
    if any(side < 4 or side > LARGEST or side & side - 1 for side in (new.width, new.height)):
        raise ImageError(f"That DDS is {new.width} × {new.height}. {SHAPE}")


def _levels(new, enough=None):
    """The bytes of a picture and of each smaller copy. `enough` is how many sizes will do, if it replaces one of the
    same size. The game has a few whose sides aren't powers of two, so those are fine then. Raises
    ImageError, with a message for the person, if the game can't use it."""
    if new.kind not in BLOCKS:
        raise ImageError(f"That DDS is uncompressed. {SHAPE}")
    if not enough:
        _check_sides(new)
    levels, wanted = [level.pixels for level in (new, *new.copies)], max(new.width, new.height).bit_length()
    # The copies below 4 by 4 are one block each. Some programs leave them out.
    if enough:
        wanted = min(wanted, enough)  # some files leave out the smallest, or have only one
    if len(levels) < wanted and len(levels[-1]) > BLOCKS[new.kind]:
        raise ImageError(f"That DDS has {'only some of its' if new.copies else 'no'} mipmaps. {SHAPE}")
    return (levels + [levels[-1]] * (wanted - len(levels)))[:wanted]


def _describe(out, at, new, copies):
    struct.pack_into(">II", out, at + 0x20, CODES[new.kind], CODES[new.kind])
    struct.pack_into(">HHB", out, at + 0x30, new.width, new.height, copies)


def _plain_levels(new, enough=None):
    """The same for a texture that has to stay uncompressed. Any .dds will do, as nothing gets lost."""
    if not enough:
        _check_sides(new)
    new = images.plain(new)
    if len(new.copies) + 1 < max(new.width, new.height).bit_length():
        new = images.shrunk(new)
    return [_turned(level.pixels) for level in (new, *new.copies)]


@_checked
def replace(data, index, new):
    """The file with another picture for one texture, of any size and format. Nothing else in it changes."""
    parts, texture, pixels, (kind, width, height, copies) = _find(data, index)
    if kind is None:
        raise ImageError("unknown format")
    enough = copies if (width, height) == (new.width, new.height) else None
    levels = _plain_levels(new, enough)[:enough] if kind == "BGRA" else _levels(new, enough)
    fresh = b"".join(levels)
    old = parts[pixels]
    table, = struct.unpack_from(">I", data, 0x30)
    base, = struct.unpack_from(">I", data, 0x44)
    if sum(part.kind == TEXTURE and _described(data, part)[0] == pixels for part in parts) > 1:
        raise ImageError("shared pixels")
    after = [i for i, part in enumerate(parts) if part.kind == PIXELS and part.start > old.start]
    end = old.start + old.size
    follows = min((parts[i].start for i in after), default=end)
    # Whatever follows moves by whole steps, so all of it still starts where the graphics chip needs it to.
    room = follows - end
    if after and len(fresh) != old.size:
        room = (follows - old.start - len(fresh)) % STEP
    moved = old.start + len(fresh) + room - follows
    if len(data) + moved > archives.MAX_SIZE:
        raise ImageError("That would make the file larger than 64 MB. Use a smaller DDS.")
    start = base + old.start
    out = bytearray(data[:start] + fresh + bytes(room) + data[base + follows:])
    if kind == "BGRA":
        struct.pack_into(">HHB", out, texture.start + 0x30, new.width, new.height, len(levels))
    else:
        _describe(out, texture.start, new, len(levels))
    struct.pack_into(">I", out, table + pixels * 24 + 8, len(fresh))
    for i in after:
        struct.pack_into(">I", out, table + i * 24, parts[i].start + moved)
    struct.pack_into(">I", out, 0x4C, len(out) - base)  # some tools leave the old size here
    return bytes(out)


@_checked
def renamed(data, change):
    """The file with other names for its textures, as the game finds some of them by name. `change` gives the new name
    for an old one, without endings."""
    parts = _parts(data)
    count, = struct.unpack_from(">I", data, 0x20)
    table, = struct.unpack_from(">I", data, 0x30)
    base, = struct.unpack_from(">I", data, 0x44)
    (at,) = [i for i, part in enumerate(parts) if part.kind == NAMES]
    names = parts[at]
    # Only files with nothing but textures have the names right before the list. Some tools leave an old size for the
    # names, so there can be a little room between them.
    if (any(part.kind not in (PIXELS, TEXTURE, NAMES) for part in parts)
            or any(part.start > names.start for part in parts if part.kind == TEXTURE)
            or not 0 <= table - names.start - names.size < STEP):
        raise ImageError("has more than textures in it")
    amount, = struct.unpack_from(">I", data, names.start)
    records = names.start + 8
    head, texts = bytearray(data[:records + amount * 12]), b""
    for i in range(amount):
        text, = struct.unpack_from(">I", data, records + i * 12)
        struct.pack_into(">I", head, records + i * 12, len(head) + len(texts))
        old = _text(data, text)
        bare = old.removesuffix(".Raster")
        texts += (change(bare) + old[len(bare):]).encode("latin-1") + b"\0"
    head += texts
    size = len(head) - names.start
    head += bytes(-len(head) % 4)
    start, end = len(head), len(head) + count * 24
    head += data[table:table + count * 24]
    head += bytes(-len(head) % STEP)
    struct.pack_into(">I", head, start + at * 24 + 8, size)
    struct.pack_into(">I", head, 0x30, start)
    struct.pack_into(">I", head, 0x44, len(head))
    struct.pack_into(">II", head, 0x140, end, end)
    return bytes(head) + data[base:]


def single(name, new, like=None):
    """A new file with one texture. `name` is the file's name without its ending. `like` is another file of its sort,
    as some sorts have a setting that others don't."""
    levels = _levels(new)
    fresh = b"".join(levels)
    head = bytearray(masks.header(name))
    table, = struct.unpack_from(">I", head, 0x30)
    base = -(-(table + 3 * 24) // STEP) * STEP
    head = head[:base].ljust(base, b"\0")
    struct.pack_into(">I", head, 0x44, base)
    struct.pack_into(">I", head, 0x4C, len(fresh))
    struct.pack_into(">I", head, table + 8, len(fresh))
    _describe(head, FIRST, new, len(levels))
    if like:
        (texture,) = [part for part in _parts(like) if part.kind == TEXTURE]
        head[FIRST + 0x18:FIRST + 0x1C] = like[texture.start + 0x18:texture.start + 0x1C]
    return bytes(head) + fresh
