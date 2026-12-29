"""Turns a texture into another format, so a .dds gets the one the game's own texture has.

DXT1, DXT3 and DXT5 store colors in the same way, in blocks of 4 by 4 pixels, so going from one to another keeps those
as they are. Only see-through parts change, and uncompressed pictures have to be packed.
"""

import struct
from functools import lru_cache
from operator import mul

from . import images
from .images import BLOCKS, Texture

NAMES = {"DXT1": "DXT1 (BC1)", "DXT3": "DXT3 (BC2)", "DXT5": "DXT5 (BC3)", "BGRA": "uncompressed 32-bit"}
SOLID = {"DXT1": b"", "DXT3": b"\xff" * 8, "DXT5": b"\xff\xff" + bytes(6)}
_SWAPPED = 0x55555555  # turns every pick into the one for the same color when a block's two colors trade places
# The pick for each place on the line from the second color to the first, in thirds.
_PICKS = (1, 3, 2, 0)


def converted(texture, kind):
    """A texture and its smaller copies in another format. DXT1 comes out solid."""
    if texture.kind == kind:
        return texture
    if kind == "BGRA":
        return images.plain(texture)
    levels = [Texture(kind, level.width, level.height, _level(level, kind)) for level in (texture, *texture.copies)]
    levels[0].copies = levels[1:]
    return levels[0]


def note(dds, kind):
    """What the person should know when a .dds got another format, or None if there was none."""
    texture = images.read(dds)
    if texture.kind == kind:
        return None
    text = f"Converted from {NAMES[texture.kind]} to {NAMES[kind]}."
    if kind == "DXT1" and not _solid(texture):
        text += " The alpha channel was left out, as this texture's format has none."
    return text


def _solid(texture):
    pixels = texture.pixels
    if texture.kind == "BGRA":
        return pixels[3::4].count(255) == len(pixels) // 4
    alphas = {pixels[at:at + 8] for at in range(0, len(pixels), 16)}
    return all(set(_alpha(texture.kind, block)) == {255} for block in alphas)


def _level(level, kind):
    if level.kind == "BGRA":
        return _packed(level, kind)
    pixels, size, out, known = level.pixels, BLOCKS[level.kind], [], {}
    for at in range(0, len(pixels), size):
        block = pixels[at:at + size]
        made = known.get(block)
        if made is None:
            made = known[block] = _block(block, level.kind, kind)
        out.append(made)
    return b"".join(out)


def _block(block, old, kind):
    """One block of a DXT format as another."""
    colors = block[-8:]
    first, second, picks = struct.unpack("<HHI", colors)
    if old == "DXT1":
        if first <= second and any(picks >> 2 * i & 3 > 1 for i in range(16)):
            # Only DXT1 has blocks with a color halfway and a see-through one.
            pixels = b"".join(images.rows(Texture(old, 4, 4, block)))
            return _pack(bytes(pixels[at + i] for at in range(0, 64, 4) for i in (2, 1, 0, 3)), kind)
        return SOLID[kind] + colors
    if kind == "DXT1":
        # Here the order of the two colors says which sort of block it is.
        if first < second:
            colors = struct.pack("<HHI", second, first, picks ^ _SWAPPED)
        return colors if first != second else colors[:4] + bytes(4)
    return _pack_alpha(bytes(_alpha(old, block[:8])), kind) + colors


def _alpha(kind, block):
    """The 16 alpha values of a DXT3 or DXT5 block."""
    if kind == "DXT3":
        return [value * 17 for byte in block for value in (byte & 15, byte >> 4)]
    levels, picks = images._alphas(block[0], block[1]), int.from_bytes(block[2:8], "little")
    return [levels[picks >> 3 * i & 7] for i in range(16)]


# ── Packing ────────────────────────────────────────────────────────────────

def _packed(level, kind):
    """An uncompressed picture as blocks. Pixels past an edge repeat the last ones."""
    width, height, pixels, line = level.width, level.height, level.pixels, level.width * 4
    lines = [pixels[y * line:(y + 1) * line] for y in range(height)]
    if width % 4:
        lines = [row + row[-4:] * (-width % 4) for row in lines]
    lines += lines[-1:] * (-height % 4)
    out, known = [], {}
    for y in range(0, len(lines), 4):
        a, b, c, d = lines[y:y + 4]
        for x in range(0, len(a), 16):
            block = a[x:x + 16] + b[x:x + 16] + c[x:x + 16] + d[x:x + 16]
            made = known.get(block)
            if made is None:
                made = known[block] = _pack(block, kind)
            out.append(made)
    return b"".join(out)


def _pack(block, kind):
    """16 BGRA pixels as one block."""
    colors = _pack_colors(block[2::4], block[1::4], block[0::4])
    return colors if kind == "DXT1" else _pack_alpha(block[3::4], kind) + colors


@lru_cache(maxsize=65536)
def _pack_alpha(alpha, kind):
    if kind == "DXT3":
        small = [(value + 8) // 17 for value in alpha]
        return bytes(small[i] | small[i + 1] << 4 for i in range(0, 16, 2))
    high, low = max(alpha), min(alpha)
    if high == low:
        return bytes((high, low)) + bytes(6)
    span, picks = high - low, 0
    for i, value in enumerate(alpha):
        step = ((high - value) * 14 + span) // (2 * span)  # 0 is the highest and 7 the lowest
        picks |= (0 if step == 0 else 1 if step == 7 else step + 1) << 3 * i
    return bytes((high, low)) + picks.to_bytes(6, "little")


@lru_cache(maxsize=None)
def _flat(value, bits):
    """The two numbers, and the picked place between them in thirds, that come closest to one value of a color."""
    top = (1 << bits) - 1
    wide = [v << 8 - bits | v >> 2 * bits - 8 for v in range(top + 1)]
    near = value * top // 255
    found = [(abs((2 * wide[a] + wide[b]) // 3 - value), abs(a - b), a, b)
             for a in range(max(0, near - 3), min(top, near + 3) + 1) for b in range(max(0, near - 3), min(top, near + 3) + 1)]
    return min(found)[2:]


def _pack_colors(red, green, blue):
    """The colors of 16 pixels as two that are stored, and which mix of them each pixel gets."""
    r_low, r_high, g_low, g_high, b_low, b_high = min(red), max(red), min(green), max(green), min(blue), max(blue)
    if r_low == r_high and g_low == g_high and b_low == b_high:
        (r1, r2), (g1, g2), (b1, b2) = _flat(r_low, 5), _flat(g_low, 6), _flat(b_low, 5)
        first, second = r1 << 11 | g1 << 5 | b1, r2 << 11 | g2 << 5 | b2
        if first == second:
            return struct.pack("<HHI", first, second, 0)
        return struct.pack("<HHI", first, second, 0xAAAAAAAA) if first > second else struct.pack("<HHI", second, first, 0xFFFFFFFF)
    # The pixels' colors are close to a line. It starts from the color that differs most.
    r_mid, g_mid, b_mid = sum(red) / 16, sum(green) / 16, sum(blue) / 16
    r_off, g_off, b_off = [v - r_mid for v in red], [v - g_mid for v in green], [v - b_mid for v in blue]
    widest = max((g_high - g_low, 0, g_off), (r_high - r_low, 1, r_off), (b_high - b_low, 2, b_off))[2]
    r_way = sum(map(mul, widest, r_off))
    g_way = sum(map(mul, widest, g_off))
    b_way = sum(map(mul, widest, b_off))
    along = [r * r_way + g * g_way + b * b_way for r, g, b in zip(r_off, g_off, b_off)]
    length = r_way * r_way + g_way * g_way + b_way * b_way
    ends = [(r_mid + r_way * t, g_mid + g_way * t, b_mid + b_way * t) for t in (max(along) / length, min(along) / length)]
    best = None
    for _ in range(2):
        (r1, g1, b1), (r2, g2, b2) = [_stored(*end) for end in ends]
        first, second = r1 << 11 | g1 << 5 | b1, r2 << 11 | g2 << 5 | b2
        r1, g1, b1, r2, g2, b2 = (r1 << 3 | r1 >> 2, g1 << 2 | g1 >> 4, b1 << 3 | b1 >> 2,
                                  r2 << 3 | r2 >> 2, g2 << 2 | g2 >> 4, b2 << 3 | b2 >> 2)
        r_way, g_way, b_way = r1 - r2, g1 - g2, b1 - b2
        length = r_way * r_way + g_way * g_way + b_way * b_way
        if not length:
            thirds = [0] * 16
        else:
            scale, start = 3 / length, 0.5 - 3 * (r2 * r_way + g2 * g_way + b2 * b_way) / length
            r_way, g_way, b_way = r_way * scale, g_way * scale, b_way * scale
            thirds = [0 if t < 1 else 3 if t >= 3 else int(t)
                      for t in [r * r_way + g * g_way + b * b_way + start for r, g, b in zip(red, green, blue)]]
        r_mix, g_mix, b_mix = [(r2 * (3 - t) + r1 * t) / 3 for t in range(4)], [(g2 * (3 - t) + g1 * t) / 3 for t in range(4)], [
            (b2 * (3 - t) + b1 * t) / 3 for t in range(4)]
        wrong = sum([(r - r_mix[t]) ** 2 + (g - g_mix[t]) ** 2 + (b - b_mix[t]) ** 2
                     for r, g, b, t in zip(red, green, blue, thirds)])
        if best is None or wrong < best[0]:
            best = wrong, first, second, thirds
        else:
            break
        # Which two colors would have been best for these picks?
        aa = sum([t * t for t in thirds])
        ab = sum([t * (3 - t) for t in thirds])
        bb = sum([(3 - t) * (3 - t) for t in thirds])
        whole = aa * bb - ab * ab
        if not whole:
            break
        ends = [[], []]
        for color, total in ((red, r_mid * 48), (green, g_mid * 48), (blue, b_mid * 48)):
            a = sum(map(mul, thirds, color))
            b = total - a
            ends[0].append(3 * (a * bb - b * ab) / whole)
            ends[1].append(3 * (b * aa - a * ab) / whole)
    _, first, second, thirds = best
    picks = 0
    for i, t in enumerate(thirds):
        picks |= _PICKS[t] << 2 * i
    if first < second:
        first, second, picks = second, first, picks ^ _SWAPPED
    return struct.pack("<HHI", first, second, picks if first != second else 0)


def _stored(red, green, blue):
    """A color in the few bits a block has for it."""
    return (min(31, max(0, int(red * 31 / 255 + 0.5))), min(63, max(0, int(green * 63 / 255 + 0.5))),
            min(31, max(0, int(blue * 31 / 255 + 0.5))))
