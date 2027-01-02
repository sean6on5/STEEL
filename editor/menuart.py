"""Swaps the picture in one of the PS3 menus' small archives, such as the logo in t0.big.

Each has one uncompressed .dds, and a few small files that say where it goes on the screen. Those stay as they are, so a
new picture has to have the size of the old one.
"""

import struct

from . import archives, images
from .images import ImageError
from .masks import plain_header, to_dds

STEP = 64  # files start at a multiple of this
HEADER = 128  # of a .dds


class XboxFile(ImageError):
    pass


def _entries(data):
    """[(where the list has it, start, size)]"""
    if data[:4] != b"BIGF":
        raise ImageError("not a menu archive")
    count, = struct.unpack_from(">I", data, 8)
    found, at = [], 16
    for _ in range(count):
        found.append((at, *struct.unpack_from(">II", data, at)))
        at = data.index(b"\0", at + 8) + 1
    return found


def _find(data):
    """(every entry, the entry with the picture, the picture, its .dds header)"""
    try:
        entries = _entries(data)
        for entry in entries:
            inside = data[entry[1]:entry[1] + entry[2]]
            if len(inside) > 5:
                inside = archives.unpack(inside)
                if inside.startswith(b"DDS "):
                    return entries, entry, images.read(inside), inside[:HEADER]
                if inside.startswith(b"XPR2"):
                    raise XboxFile("Pictures can only be imported into a PS3 mod, and this is an Xbox 360 file.")
    except (struct.error, IndexError, ValueError) as ex:
        raise ex if isinstance(ex, ImageError) else ImageError("damaged") from ex
    raise ImageError("no picture")


def files(data):
    """[(what is in it, without its compression, its name)] for every file in an archive."""
    try:
        found = []
        for at, start, size in _entries(data):
            inside = data[start:start + size]
            name = data[at + 8:data.index(b"\0", at + 8)].decode("latin-1").replace("\\", "/")
            found.append((archives.unpack(inside) if len(inside) > 5 else inside, name))
        return found
    except (struct.error, IndexError, ValueError) as ex:
        raise ImageError("damaged") from ex


def put_file(data, number, fresh):
    """The archive with other bytes for the file with that place in the list. They're stored uncompressed."""
    entries = _entries(data)
    return _swapped(data, entries, *entries[number], fresh)


def picture(data):
    return _find(data)[2]


def replace(data, new):
    """The archive with another picture. It's stored uncompressed, whatever the .dds was."""
    entries, (listed, start, size), old, head = _find(data)
    if (new.width, new.height) != (old.width, old.height):
        raise ImageError(f"That DDS is {new.width} × {new.height}. This picture has to be {old.width} × {old.height}. "
                         "Save it in that size in Photoshop and import it again.")
    new = images.plain(new)
    single = images.Texture("BGRA", new.width, new.height, new.pixels)
    made = plain_header(single)
    # The game's own header only differs in bytes that programs may use as they like, so it can stay.
    return _swapped(data, entries, listed, start, size, (head if (head[:32], head[76:]) == (made[:32], made[76:]) else made) + single.pixels)


def replace_as_is(data, new):
    """The archive with another picture, in the size and format that one has. For player cards, which are DXT5."""
    entries, (listed, start, size), _, _ = _find(data)
    return _swapped(data, entries, listed, start, size, to_dds(new))


def _swapped(data, entries, listed, start, size, fresh):
    """The archive with other bytes for one of its files. The ones after it move."""
    after = [entry for entry in entries if entry[1] > start]
    follows = min((entry[1] for entry in after), default=start + size)
    room = -(start + len(fresh)) % STEP if after else 0
    moved = start + len(fresh) + room - follows
    out = bytearray(data[:start] + fresh + bytes(room) + data[follows:])
    struct.pack_into(">I", out, listed + 4, len(fresh))
    for at, begins, _ in after:
        struct.pack_into(">I", out, at, begins + moved)
    struct.pack_into("<I", out, 4, struct.unpack_from("<I", data, 4)[0] + moved)
    return bytes(out)
