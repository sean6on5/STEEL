"""Turns .dds pictures into goalie mask paints, and back.

Every mask paint in the PS3 game is the same kind of file: one 512 by 512 DXT1 texture with all its smaller copies,
after a header in which only the texture's name differs. The .dds has the same bytes for the picture.
"""

import os
import shutil
import struct

from . import dxt
from .dbfile import SaveError
from .images import BLOCKS, ImageError, read

SIDE = 512
COPIES = 9  # 256 by 256 down to 1 by 1
LARGEST_FILE = 64 * 1024 * 1024
PIXELS = 0x280  # where the picture starts
NAME = 0x1A4
WANTED = "Mask paints have to be 512 × 512, in DXT1, DXT3, DXT5 or uncompressed, with mipmaps. Save it that way in Photoshop and import it again."

# The header up to the name, and what follows it. The words that depend on the name's length are filled in by header().
_BEFORE = bytes.fromhex("""
89525734 70733300 0d0a1a0a 01200400 34353400 30303000 00000000 04000000
00000003 00000003 00000080 00000000 00000000 000000c0 00000000 00000000
00000000 00000280 00000080 0002aab8 00000080 00000000 00000001 00000000
00000001 00000000 00000001 00000000 00000001 000241e0 00000004 00000000
00000001 00000000 00000001 00000000 00000001 00000000 00000001 00000000
00000001 00000000 00000000 00000000 00000000 00000000 00000000 00000000
00010004 00000004 0000000c 0000001c 0000004c 00000070 0000008c 00010005
00000009 0000000c 00000000 00010030 00010031 00010032 00010033 00010034
00010010 00020003 00ec0010 00010006 00000003 00000018 04000000 ffb00000
04000000 00000000 00000000 00000000 00010007 00000000 00000000 00000000
00000000 00000000 00000000 00010008 00000000 00000000 00000000 00000000
00000000 00000000 00000000 00000000 00000808 00000de1 000083f1 000083f1
0000ffff 00000000 02000200 0a000000 00000001 00001505 000001a4 00020003
00000001""")
_AFTER = bytes.fromhex("""
00000000 00000000 0002aab8 00000080 00000001 00010030 00000158 00000000
00000038 00000004 00000007 00020003 00000190 00000000 00000000 00000010
00000008 00ec0010""")


def header(name):
    """The start of a mask paint's .rpsgl. `name` is the file's name without its ending."""
    text = name.encode("ascii") + b".Raster"
    after = NAME + len(text) + 1 + 3 & ~3
    out = bytearray(PIXELS)
    out[:NAME] = _BEFORE
    out[NAME:NAME + len(text)] = text
    out[after:after + len(_AFTER)] = _AFTER
    struct.pack_into(">I", out, 0x30, after)
    struct.pack_into(">II", out, 0x140, after + len(_AFTER), after + len(_AFTER))
    struct.pack_into(">I", out, after + 0x38, len(text) + 21)
    return bytes(out)


def from_dds(data, name):
    """The .rpsgl for a .dds picture of any format. Raises ImageError, with a message for the person, if the game can't use it."""
    if data[:4] != b"DDS ":
        raise ImageError("That isn't a DDS file.")
    try:
        picture = read(data)
    except ImageError as ex:
        what = "is damaged or incomplete" if str(ex) in ("damaged", "cut short") else "has a format or size the game's masks don't use"
        raise ImageError(f"That DDS {what}. {WANTED}") from ex
    if (picture.width, picture.height) != (SIDE, SIDE):
        raise ImageError(f"That DDS is {picture.width} × {picture.height}. {WANTED}")
    levels = [picture, *picture.copies]
    # The copies below 4 by 4 are one block each, like the 4 by 4 one. Some programs leave them out.
    if len(levels) < COPIES - 1:
        raise ImageError(f"That DDS has {'only some of its' if picture.copies else 'no'} mipmaps. {WANTED}")
    picture = dxt.converted(picture, "DXT1")
    levels = [picture, *picture.copies]
    pixels = b"".join(level.pixels for level in levels[:COPIES + 1])
    return header(name) + pixels + levels[-1].pixels * (COPIES + 1 - len(levels))


def plain_header(texture):
    """The start of an uncompressed .dds, as the game's menus have them."""
    copies = len(texture.copies)
    head = struct.pack("<7I", 124, 0x2100F if copies else 0x100F, texture.height, texture.width, texture.width * 4, 0,
                       copies and copies + 1)
    pixel_format = struct.pack("<8I", 32, 0x41, 0, 32, 0xFF0000, 0xFF00, 0xFF, 0xFF000000)
    return b"DDS " + head + bytes(44) + pixel_format + struct.pack("<5I", 0x401008 if copies else 0x1000, 0, 0, 0, 0)


def to_dds(texture):
    """A .dds with the picture and its smaller copies."""
    if texture.kind not in BLOCKS:
        return plain_header(texture) + b"".join(level.pixels for level in (texture, *texture.copies))
    head = struct.pack("<7I", 124, 0xA1007 if texture.copies else 0x81007, texture.height, texture.width, len(texture.pixels), 0, 1 + len(texture.copies))
    pixel_format = struct.pack("<II4s5I", 32, 4, texture.kind.encode(), 0, 0, 0, 0, 0)
    return (b"DDS " + head + bytes(44) + pixel_format + struct.pack("<5I", 0x401008 if texture.copies else 0x1000, 0, 0, 0, 0)
            + b"".join(level.pixels for level in (texture, *texture.copies)))


def write(path, data, backup=False):
    """Writes the whole file beside the old one, then swaps it in. With `backup`, the first file that gets replaced
    is kept as a .bak file."""
    partial = f"{path}.saving"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if backup and os.path.exists(path) and not os.path.exists(f"{path}.bak"):
            shutil.copy2(path, f"{path}.bak")
        with open(partial, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(partial, path)
    except OSError as ex:
        try:
            os.remove(partial)
        except OSError:
            pass
        raise SaveError(f"Couldn't save {os.path.basename(path)}: {ex.strerror or ex}. "
                        "Check that it isn't open in another program, such as the game.") from ex
