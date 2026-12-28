"""Turns the game's textures into PNG pictures.

.dds        in the menu archives of the PS3 game
XPR2        in the menu archives of the Xbox 360 game
.rpsgl      textures players wear, PS3
.rx2        the same for Xbox 360
"""

import struct
import zlib

LARGEST = 4096
BLOCKS = {"DXT1": 8, "DXT3": 16, "DXT5": 16}
PS3_FORMATS = {0x83F1: "DXT1", 0x83F2: "DXT3", 0x83F3: "DXT5"}
# The low six bits of an Xbox 360 texture format.
XBOX_FORMATS = {6: "BGRA", 18: "DXT1", 19: "DXT3", 20: "DXT5"}
RECORD = b"\x00\x01\x00\x30"


class ImageError(ValueError):
    pass


class Texture:
    """One picture as the game stores it: DXT blocks or BGRA bytes, from the top left."""

    def __init__(self, kind, width, height, pixels):
        if not (0 < width <= LARGEST and 0 < height <= LARGEST):
            raise ImageError("odd size")
        self.kind, self.width, self.height = kind, width, height
        self.pixels = pixels[:self.size(kind, width, height)]
        if len(self.pixels) < self.size(kind, width, height):
            raise ImageError("cut short")

    @staticmethod
    def size(kind, width, height):
        if kind in BLOCKS:
            return -(-width // 4) * -(-height // 4) * BLOCKS[kind]
        return width * height * 4


# ── Reading ────────────────────────────────────────────────────────────────

def _dds(data):
    height, width = struct.unpack_from("<II", data, 12)
    flags, code, bits, *masks = struct.unpack_from("<I4s5I", data, 80)
    kind = code.decode("latin-1") if flags & 4 else "BGRA"
    if kind not in BLOCKS and not (kind == "BGRA" and bits == 32 and masks[0] == 0xFF0000):
        raise ImageError("unknown format")
    return Texture(kind, width, height, data[128:])


def _tiled(x, y, width, unit):
    """Where the Xbox 360 keeps a block or pixel, counted in blocks or pixels. `unit` is its size in bytes."""
    shift = unit.bit_length() - 1
    macro = (x >> 5) + (y >> 5) * ((width + 31) >> 5) << shift + 7
    micro = (x & 7) + ((y & 6) << 2) << shift
    offset = macro + ((micro & ~15) << 1) + (micro & 15) + ((y & 8) << 3 + shift) + ((y & 1) << 4)
    return ((offset & ~511) << 3) + ((offset & 448) << 2) + (offset & 63) + ((y & 16) << 7) + (
        ((((y & 8) >> 2) + (x >> 3)) & 3) << 6) >> shift


def _xbox(fetch, data):
    """A texture from the description the Xbox 360 graphics chip gets."""
    first, second, third = struct.unpack(">III", fetch)
    kind, order = XBOX_FORMATS.get(second & 63), second >> 6 & 3
    if kind is None:
        raise ImageError("unknown format")
    width, height = (third & 0x1FFF) + 1, (third >> 13 & 0x1FFF) + 1
    if width > LARGEST or height > LARGEST:
        raise ImageError("odd size")
    unit = BLOCKS.get(kind, 4)
    across, down = (-(-width // 4), -(-height // 4)) if kind in BLOCKS else (width, height)
    stored = max(-(-across // 32) * 32, (first >> 22 & 0x1FF) * 32 // (4 if kind in BLOCKS else 1))
    step = {1: 2, 2: 4}.get(order)
    if step:
        data = data[:len(data) - len(data) % step]
        swapped = bytearray(len(data))
        for i in range(step):
            swapped[i::step] = data[step - 1 - i::step]
        data = bytes(swapped)
    out = bytearray()
    for y in range(down):
        for x in range(across):
            at = (_tiled(x, y, stored, unit) if first >> 31 else y * stored + x) * unit
            out += data[at:at + unit]
    return Texture(kind, width, height, bytes(out))


def _xpr2(data):
    header, _, count = struct.unpack_from(">III", data, 4)
    for i in range(count):
        kind, offset = struct.unpack_from(">4sI", data, 16 + i * 16)
        if kind == b"TX2D":
            fetch = data[12 + offset + 28:12 + offset + 40]
            start, = struct.unpack(">I", fetch[4:8])
            return _xbox(fetch, data[12 + header + (start & ~0xFFF):])
    raise ImageError("no picture")


def _rx2(data):
    """The first texture of an Xbox 360 texlib, as laid out in Heck's Texture Editor."""
    count, = struct.unpack_from(">I", data, 0x20)
    table, = struct.unpack_from(">I", data, 0x30)
    header, = struct.unpack_from(">I", data, 0x44)
    pixels = description = None
    for i in range(min(count, 4096)):
        entry = struct.unpack_from(">6I", data, table + i * 24)
        if pixels is None and entry[5] in (0x00010031, 0) and entry[3] == 0x1000:
            pixels = entry[0]
        elif description is None and entry[5] == 0x00020003:
            description = entry[0]
    if pixels is None or description is None:
        raise ImageError("no picture")
    return _xbox(data[description + 0x1C:description + 0x28], data[header + pixels:])


def _rpsgl(data):
    start = 0x3A0
    if data[start:start + 4] != RECORD:
        start = next((i for i in range(0x100, min(len(data), 0x2000), 4) if data[i:i + 4] == RECORD), None)
    if start is None:
        raise ImageError("no picture")
    gpu = struct.unpack_from(">I", data, 0x44)[0] if data[:4] == b"\x89RW4" else 0x500
    before = 0
    while data[start:start + 4] == RECORD and start + 0x30 <= len(data):
        description = struct.unpack_from(">I", data, start + 4)[0] + 0x18
        end, = struct.unpack_from(">I", data, start + 0x1C)
        if description + 0x20 <= len(data):
            code, = struct.unpack_from(">H", data, description + 0x0A)
            width, height = struct.unpack_from(">HH", data, description + 0x18)
            if code in PS3_FORMATS and 0 < width <= LARGEST and 0 < height <= LARGEST:
                size = Texture.size(PS3_FORMATS[code], width, height)
                # Some files list sizes that only make sense from the header's own offset.
                offset = before + (gpu if end - before < size // 4 else 0x500)
                if offset + size <= len(data):
                    return Texture(PS3_FORMATS[code], width, height, data[offset:])
        before = end
        start += 0x30
    raise ImageError("no picture")


def read(data):
    """The first picture in a texture file, without its compression."""
    try:
        if data[:4] == b"DDS ":
            return _dds(data)
        if data[:4] == b"XPR2":
            return _xpr2(data)
        if data[:7] == b"\x89RW4xb2":
            return _rx2(data)
        return _rpsgl(data)
    except struct.error as ex:
        raise ImageError("damaged") from ex


# ── Drawing ────────────────────────────────────────────────────────────────

def _colors(a, b, four):
    out = []
    for c in (a, b):
        red, green, blue = c >> 11, c >> 5 & 63, c & 31
        out.append((red << 3 | red >> 2, green << 2 | green >> 4, blue << 3 | blue >> 2))
    p, q = out
    if four:
        out.append(tuple((2 * x + y) // 3 for x, y in zip(p, q)))
        out.append(tuple((x + 2 * y) // 3 for x, y in zip(p, q)))
    else:
        out.append(tuple((x + y) // 2 for x, y in zip(p, q)))
        out.append((0, 0, 0))
    return [bytes(c) for c in out]


def _alphas(a, b):
    if a > b:
        return [a, b, *(((7 - i) * a + i * b) // 7 for i in range(1, 7))]
    return [a, b, *(((5 - i) * a + i * b) // 5 for i in range(1, 5)), 0, 255]


def _blocks(texture, alpha):
    """Rows of RGBA bytes from DXT blocks."""
    kind, pixels, size = texture.kind, texture.pixels, BLOCKS[texture.kind]
    across = -(-texture.width // 4)
    solid = [b"\xff"] * 16
    for top in range(0, len(pixels), across * size):
        rows = [bytearray(), bytearray(), bytearray(), bytearray()]
        for at in range(top, top + across * size, size):
            see = solid
            if alpha and kind == "DXT5":
                levels = [bytes((v,)) for v in _alphas(pixels[at], pixels[at + 1])]
                picks = int.from_bytes(pixels[at + 2:at + 8], "little")
                see = [levels[picks >> 3 * i & 7] for i in range(16)]
            elif alpha and kind == "DXT3":
                picks = int.from_bytes(pixels[at:at + 8], "little")
                see = [bytes(((picks >> 4 * i & 15) * 17,)) for i in range(16)]
            a, b, picks = struct.unpack_from("<HHI", pixels, at + size - 8)
            four = size == 16 or a > b
            colors = _colors(a, b, four)
            for i in range(16):
                pick = picks >> 2 * i & 3
                rows[i >> 2] += colors[pick] + (b"\0" if not four and pick == 3 else see[i])
        yield from rows


def png(texture, alpha=True):
    """PNG bytes. Without `alpha`, the alpha channel is left out: on gear and faces it is shine, not see-through."""
    width, height = texture.width, texture.height
    if texture.kind in BLOCKS:
        lines = [bytes(row[:width * 4]) for row in _blocks(texture, alpha)][:height]
    else:
        whole = bytearray(texture.pixels)
        whole[0::4], whole[2::4] = texture.pixels[2::4], texture.pixels[0::4]
        if not alpha:
            whole[3::4] = b"\xff" * (width * height)
        lines = [bytes(whole[y * width * 4:(y + 1) * width * 4]) for y in range(height)]

    def chunk(name, body):
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(b"\0" + line for line in lines), 3)) + chunk(b"IEND", b""))
