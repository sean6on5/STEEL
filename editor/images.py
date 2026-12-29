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
# The numbers newer .dds files have for the same formats.
DX10_FORMATS = {71: "DXT1", 72: "DXT1", 74: "DXT3", 75: "DXT3", 77: "DXT5", 78: "DXT5"}
# For uncompressed ones, the bytes of each pixel, and which are red, green, blue and alpha.
DX10_PLAIN = {28: (4, 0, 1, 2, 3), 29: (4, 0, 1, 2, 3), 87: (4, 2, 1, 0, 3), 91: (4, 2, 1, 0, 3), 88: (4, 2, 1, 0, None),
              93: (4, 2, 1, 0, None)}
RECORD = b"\x00\x01\x00\x30"


class ImageError(ValueError):
    pass


class Texture:
    """One picture as the game stores it: DXT blocks or BGRA bytes, from the top left."""

    def __init__(self, kind, width, height, pixels):
        if not (0 < width <= LARGEST and 0 < height <= LARGEST):
            raise ImageError("odd size")
        self.kind, self.width, self.height = kind, width, height
        self.copies = []  # smaller ones, each half the size, for files that have them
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
    copies, = struct.unpack_from("<I", data, 28)
    flags, code, bits, *masks = struct.unpack_from("<I4s5I", data, 80)
    kind = code.decode("latin-1") if flags & 4 else "BGRA"
    start, order = 128, None
    if kind == "DX10":
        code, start = struct.unpack_from("<I", data, 128)[0], 148
        kind, order = DX10_FORMATS.get(code), DX10_PLAIN.get(code)
    elif kind == "BGRA":
        order = _order(bits, masks if flags & 1 else [*masks[:3], 0])
    if order:
        kind = "BGRA"
        if order != (4, 2, 1, 0, 3):
            data, start = _reordered(data[start:], *order), 0
    elif kind not in BLOCKS:
        raise ImageError("unknown format")
    picture = Texture(kind, width, height, data[start:])
    picture.copies = _copies(picture, data, start, copies)
    return picture


def _order(bits, masks):
    """(bytes for each pixel, and which of them are red, green, blue and alpha) of an uncompressed .dds. Alpha is None
    if there is none."""
    places = {0xFF << 8 * i: i for i in range(4)}
    if bits not in (24, 32) or any(mask not in places for mask in masks[:3]):
        raise ImageError("unknown format")
    return bits // 8, *(places[mask] for mask in masks[:3]), places.get(masks[3])


def _reordered(pixels, step, red, green, blue, alpha):
    """Pixels in any order as BGRA."""
    pixels = pixels[:len(pixels) - len(pixels) % step]
    out = bytearray(b"\xff") * (len(pixels) // step * 4)
    for to, place in enumerate((blue, green, red, alpha)):
        if place is not None:
            out[to::4] = pixels[place::step]
    return bytes(out)


def _copies(picture, data, offset, count):
    """The smaller copies that follow a picture, which counts as one of `count` itself."""
    kind, width, height, found = picture.kind, picture.width, picture.height, []
    for _ in range(count - 1):
        if width == height == 1:
            break
        offset += Texture.size(kind, width, height)
        width, height = max(1, width // 2), max(1, height // 2)
        if offset + Texture.size(kind, width, height) > len(data):
            break
        found.append(Texture(kind, width, height, data[offset:]))
    return found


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


def _rpsgl(data, widest):
    start = next((i for i in range(0x100, min(len(data), 0x2000), 4) if data[i:i + 4] == RECORD), None)
    if start is None:
        raise ImageError("no picture")
    pixels, = struct.unpack_from(">I", data, 0x44)
    while data[start:start + 4] == RECORD:
        offset, = struct.unpack_from(">I", data, start - 0x14)
        description = struct.unpack_from(">I", data, start + 4)[0] + 0x18
        code, = struct.unpack_from(">H", data, description + 0x0A)
        if code in PS3_FORMATS:
            width, height, copies = struct.unpack_from(">HHB", data, description + 0x18)
            break
        start += 0x30
    else:
        raise ImageError("no picture")
    kind, offset = PS3_FORMATS[code], pixels + offset
    # Smaller copies of the picture follow it, each half as wide and high.
    while widest and width > widest and copies > 1 and min(width, height) > 8:
        offset += Texture.size(kind, width, height)
        width, height, copies = width // 2, height // 2, copies - 1
    picture = Texture(kind, width, height, data[offset:])
    picture.copies = _copies(picture, data, offset, copies)
    return picture


def read(data, widest=None):
    """The first picture in a texture file. With `widest`, a smaller copy no wider than that, if the file has one."""
    try:
        if data[:4] == b"DDS ":
            return _dds(data)
        if data[:4] == b"XPR2":
            return _xpr2(data)
        if data[:7] == b"\x89RW4xb2":
            return _rx2(data)
        return _rpsgl(data, widest)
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


def rows(texture, alpha=True):
    """RGBA bytes for each line. Without `alpha` it is solid: on gear and faces, alpha is shine, not see-through."""
    width, height = texture.width, texture.height
    if texture.kind in BLOCKS:
        return [bytes(row[:width * 4]) for row in _blocks(texture, alpha)][:height]
    whole = bytearray(texture.pixels)
    whole[0::4], whole[2::4] = texture.pixels[2::4], texture.pixels[0::4]
    if not alpha:
        whole[3::4] = b"\xff" * (width * height)
    return [bytes(whole[y * width * 4:(y + 1) * width * 4]) for y in range(height)]


def plain(texture):
    """A texture and its smaller copies, uncompressed."""
    if texture.kind == "BGRA":
        return texture
    out = []
    for level in (texture, *texture.copies):
        whole = bytearray(b"".join(rows(level)))
        whole[0::4], whole[2::4] = whole[2::4], whole[0::4]
        out.append(Texture("BGRA", level.width, level.height, bytes(whole)))
    out[0].copies = out[1:]
    return out[0]


def shrunk(texture):
    """An uncompressed texture with all of its smaller copies made anew."""
    levels = [Texture("BGRA", texture.width, texture.height, texture.pixels)]
    while levels[-1].width > 1 or levels[-1].height > 1:
        big = levels[-1]
        width, height, line = max(1, big.width // 2), max(1, big.height // 2), big.width * 4
        across, down = 4 if big.width > 1 else 0, line if big.height > 1 else 0
        out = bytearray()
        for y in range(height):
            for x in range(width):
                at = y * (2 if down else 1) * line + x * (8 if across else 4)
                spots = (at, at + across, at + down, at + across + down)
                out += bytes(sum(big.pixels[spot + i] for spot in spots) >> 2 for i in range(4))
        levels.append(Texture("BGRA", width, height, bytes(out)))
    levels[0].copies = levels[1:]
    return levels[0]


# How often each of the four colors is picked in one row of a block.
_PICKS = [tuple(sum(row >> 2 * i & 3 == pick for i in range(4)) for pick in range(4)) for row in range(256)]


def quarter(texture):
    """A quarter as wide and high. Each block becomes one pixel, which is much faster than drawing it all."""
    kind, pixels, size = texture.kind, texture.pixels, BLOCKS.get(texture.kind)
    if not size:
        return texture
    out = bytearray()
    for at in range(0, len(pixels), size):
        a, b = struct.unpack_from("<HH", pixels, at + size - 8)
        four = size == 16 or a > b
        colors = _colors(a, b, four)
        counts = [sum(row) for row in zip(*(_PICKS[row] for row in pixels[at + size - 4:at + size]))]
        solid = 255 if four else (16 - counts[3]) * 255 // 16
        if kind == "DXT3":
            solid = sum((v >> 4) + (v & 15) for v in pixels[at:at + 8]) * 17 // 16
        elif kind == "DXT5":
            levels, picks = _alphas(pixels[at], pixels[at + 1]), int.from_bytes(pixels[at + 2:at + 8], "little")
            solid = sum(levels[picks >> 3 * i & 7] for i in range(16)) // 16
        for channel in (2, 1, 0):
            out.append(sum(color[channel] * n for color, n in zip(colors, counts)) >> 4)
        out.append(solid)
    return Texture("BGRA", -(-texture.width // 4), -(-texture.height // 4), bytes(out))


def trim(lines):
    """Cuts off see-through edges."""
    def seen(line):
        return line[3::4].strip(b"\0")
    used = [i for i, line in enumerate(lines) if seen(line)]
    if not used:
        return lines
    lines = lines[used[0]:used[-1] + 1]
    left = min(len(a) - len(a.lstrip(b"\0")) for a in (line[3::4] for line in lines) if a.strip(b"\0"))
    right = max(len(line[3::4].rstrip(b"\0")) for line in lines)
    return [line[left * 4:right * 4] for line in lines]


def dyed(details, masks, colors):
    """Gear as it looks with some colors. Red, green and blue in each mask say where the next three colors go,
    and the details, such as straps and stitching, go on top."""
    lines = [bytearray(line) for line in rows(details)]
    width, height = details.width, details.height
    layers = [(rows(mask, alpha=False), mask.width / width, mask.height / height) for mask in masks]
    for y, line in enumerate(lines):
        over = [(layer[min(len(layer) - 1, int(y * down))], across) for layer, across, down in layers]
        for x in range(width):
            at = x * 4
            solid = line[at + 3]
            if solid < 255:
                red = green = blue = 0
                for i, (mask, across) in enumerate(over):
                    spot = int(x * across) * 4
                    for zone in (0, 1, 2):
                        if amount := mask[spot + zone]:
                            r, g, b = colors[(i * 3 + zone) % len(colors)]
                            red, green, blue = red + r * amount, green + g * amount, blue + b * amount
                clear = 255 - solid
                for i, value in enumerate((red, green, blue)):
                    line[at + i] = (line[at + i] * solid + min(255, value // 255) * clear) // 255
                line[at + 3] = 255
    return [bytes(line) for line in lines]


def png(lines):
    """PNG bytes for lines of RGBA."""
    def chunk(name, body):
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))
    size = struct.pack(">IIBBBBB", len(lines[0]) // 4, len(lines), 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", size)
            + chunk(b"IDAT", zlib.compress(b"".join(b"\0" + line for line in lines), 3)) + chunk(b"IEND", b""))
