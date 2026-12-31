"""Makes every size of a team's logo from the main one.

The places, masks and opacities are those of the PSD templates in the LogoMenuTextureTool folder. Shadows, bevels and
other layer effects aren't drawn, as the main logo already has its own. The social media logo has no template, so its
frame was worked out from the original game's 200 icons with the same one. The pictures are in editor/logos.
"""

import math
import re
import struct
import zlib
from collections import namedtuple
from functools import lru_cache
from operator import mul
from pathlib import Path

from . import images
from .images import ImageError, Texture

PICTURES = Path(__file__).parent / "logos"
MAIN, SMALL = "logomain", "logosmall"
SIDE = 256
LARGEST = 2048  # of a picture to start from
SOLID = 128  # alpha from here on counts as logo and not as its shadow

# `box` is where the whole main logo goes: left, top, right, bottom. With `fit`, only the solid part of it goes there,
# in its own shape. `mask` and `back` are the names of pictures.
Recipe = namedtuple("Recipe", "width height box opacity mask back fit", defaults=(1.0, None, None, False))
RECIPES = {
    "logowide": Recipe(256, 256, (0, 0, 256, 256), 1.0, "wide_mask"),
    SMALL: Recipe(128, 64, (25.75, -6.75, 102.25, 69.75), 1.0, "small_mask"),
    "logocalendar": Recipe(128, 128, (0, -9, 89, 80), 242 / 255, "calendar_mask"),
    "logodynasty": Recipe(128, 128, (4, 3, 126, 125)),
    "logoreflection": Recipe(256, 512, (21.6824, 22.6824, 233.3176, 234.3176)),
    "logosocial": Recipe(128, 128, (9, 9, 69, 69), 1.0, "social_mask", "social_back", True),
}
MOST_ZOOM = 400  # percent
ICE = 166 / 255  # opacity of the scratches on the small logo's background


def color(text):
    """(red, green, blue) for a color such as #0a1f5c."""
    if not isinstance(text, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", text):
        raise ValueError
    return tuple(bytes.fromhex(text[1:]))


# ── Reading ────────────────────────────────────────────────────────────────

def read_png(data):
    """A .png as an uncompressed Texture."""
    try:
        return _read_png(data)
    except (struct.error, zlib.error, IndexError) as ex:
        raise ImageError("That PNG is damaged or incomplete.") from ex


def _read_png(data):
    at, packed, palette, clear = 8, [], b"", b""
    width, height, bits, kind, _, _, laced = struct.unpack_from(">IIBBBBB", data, 16)
    while at < len(data):
        size, name = struct.unpack_from(">I4s", data, at)
        body = data[at + 8:at + 8 + size]
        if name == b"IDAT":
            packed.append(body)
        elif name == b"PLTE":
            palette = body
        elif name == b"tRNS":
            clear = body
        elif name == b"IEND":
            break
        at += size + 12
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(kind)
    if laced or not channels or bits not in (8, 16) and kind != 3:
        raise ImageError("The editor can't read this sort of PNG. Save it as a 24-bit PNG with transparency, not interlaced.")
    if not (0 < width <= LARGEST and 0 < height <= LARGEST):
        raise ImageError(f"That PNG is {width} × {height}. Use one of {SIDE} × {SIDE}, or up to {LARGEST} × {LARGEST}.")
    line, step = -(-width * channels * bits // 8), max(1, channels * bits // 8)
    # One byte more than there should be is enough to tell that a file isn't what it says.
    raw = zlib.decompressobj().decompress(b"".join(packed), (line + 1) * height + 1)
    if len(raw) < (line + 1) * height:
        raise ImageError("That PNG is damaged or incomplete.")
    lines, above = [], bytearray(line)
    for y in range(height):
        start = y * (line + 1)
        above = _unfiltered(raw[start], bytearray(raw[start + 1:start + 1 + line]), above, step)
        lines.append(above)
    pixels = b"".join(lines)
    out = bytearray(b"\xff") * (width * height * 4)
    if kind == 3:
        if bits < 8:
            top = (1 << bits) - 1
            pixels = bytes(row[x * bits // 8] >> 8 - bits - x * bits % 8 & top for row in lines for x in range(width))
        colors = [palette[i::3].ljust(256, b"\0") for i in range(3)]
        for to, table in ((2, colors[0]), (1, colors[1]), (0, colors[2]), (3, clear.ljust(256, b"\xff"))):
            out[to::4] = pixels.translate(table)
        return Texture("BGRA", width, height, bytes(out))
    if bits == 16:
        pixels = pixels[::2]
    for to, place in enumerate({1: (0, 0, 0), 2: (0, 0, 0, 1), 3: (2, 1, 0), 4: (2, 1, 0, 3)}[channels]):
        out[to::4] = pixels[place::channels]
    if clear and channels in (1, 3) and bits == 8:
        gone = clear[1::2][::-1] if channels == 3 else clear[1:2] * 3
        for at in range(0, len(out), 4):
            if out[at:at + 3] == gone:
                out[at + 3] = 0
    return Texture("BGRA", width, height, bytes(out))


def _unfiltered(way, row, above, step):
    if way == 1:
        for i in range(step, len(row)):
            row[i] = row[i] + row[i - step] & 255
    elif way == 2:
        row = bytearray([a + b & 255 for a, b in zip(row, above)])
    elif way == 3:
        for i in range(len(row)):
            row[i] = row[i] + ((row[i - step] if i >= step else 0) + above[i] >> 1) & 255
    elif way == 4:
        for i in range(len(row)):
            left, up, corner = (row[i - step], above[i], above[i - step]) if i >= step else (0, above[i], 0)
            a, b, c = abs(up - corner), abs(left - corner), abs(left + up - 2 * corner)
            row[i] = row[i] + (left if a <= b and a <= c else up if b <= c else corner) & 255
    elif way:
        raise ImageError("That PNG is damaged or incomplete.")
    return row


def read(data):
    """The main logo from a .png or .dds, as an uncompressed 256 × 256 Texture."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        picture = read_png(data)
    elif data[:4] == b"DDS ":
        try:
            picture = images.read(data)
        except ImageError as ex:
            raise ImageError("That DDS can't be read. Save it as DXT1, DXT3, DXT5 or uncompressed, or as a PNG.") from ex
        if max(picture.width, picture.height) > LARGEST:
            raise ImageError(f"That DDS is {picture.width} × {picture.height}. Use one of {SIDE} × {SIDE}.")
        picture = images.plain(picture)
    else:
        raise ImageError("That isn't a PNG or DDS file.")
    alpha = picture.pixels[3::4]
    if not any(alpha):
        raise ImageError("That picture is empty.")
    if min(alpha) == 255:
        raise ImageError("That picture has no transparent background, so its logo can't be told apart. "
                         "Save it with transparency and choose it again.")
    if (picture.width, picture.height) == (SIDE, SIDE):
        return Texture("BGRA", SIDE, SIDE, picture.pixels)
    # Another size is fitted in, in its own shape.
    scale = SIDE / max(picture.width, picture.height)
    across, down = (SIDE - picture.width * scale) / 2, (SIDE - picture.height * scale) / 2
    return _texture(_placed(_planes(picture), (across, down, SIDE - across, SIDE - down), SIDE, SIDE), SIDE, SIDE)


# ── Drawing ────────────────────────────────────────────────────────────────
# Pictures being drawn are four planes of rows, for blue, green, red and alpha, from 0 to 1. Colors are multiplied by alpha.

def _planes(texture):
    pixels, width = texture.pixels, texture.width
    rows = [pixels[at:at + width * 4] for at in range(0, len(pixels), width * 4)]
    alpha = [[a / 255 for a in row[3::4]] for row in rows]
    return [*([[c * a / 255 for c, a in zip(row[i::4], see)] for row, see in zip(rows, alpha)] for i in range(3)), alpha]


def _texture(planes, width, height):
    out = bytearray(width * height * 4)
    alpha = [min(1.0, max(0.0, a)) for row in planes[3] for a in row]
    out[3::4] = bytes(int(a * 255 + 0.5) for a in alpha)
    for i in range(3):
        flat = (c for row in planes[i] for c in row)
        out[i::4] = bytes(min(255, max(0, int(c / a * 255 + 0.5))) if a > 0.001 else 0 for c, a in zip(flat, alpha))
    return Texture("BGRA", width, height, bytes(out))


def _weights(size, start, end, count):
    """For each of `count` pixels, the first of the `size` old ones it is mixed from, and how much of each."""
    scale = size / (end - start)
    wide = 3 * max(1.0, scale)
    found = []
    for i in range(count):
        middle = (i + 0.5 - start) * scale
        first, last = math.ceil(middle - wide - 0.5), math.floor(middle + wide - 0.5)
        amounts = [_lanczos((at + 0.5 - middle) * 3 / wide) for at in range(first, last + 1)]
        whole = sum(amounts)
        # What is past an edge is see-through.
        inside = [a / whole for at, a in enumerate(amounts, first) if 0 <= at < size]
        found.append((min(max(first, 0), size), inside))
    return found


def _lanczos(x):
    if abs(x) < 1e-9:
        return 1.0
    return 3 * math.sin(math.pi * x) * math.sin(math.pi * x / 3) / (math.pi * x) ** 2 if abs(x) < 3 else 0.0


def _resized(rows, weights):
    """Rows of another width. Each comes out as a column."""
    return list(zip(*[[sum(map(mul, row[at:at + len(some)], some)) for at, some in weights] for row in rows]))


def _placed(planes, box, width, height):
    """A picture scaled so that all of it goes in a box on an empty one of this size."""
    left, top, right, bottom = box
    rows, columns = len(planes[0]), len(planes[0][0])
    if box == (0, 0, columns, rows) == (0, 0, width, height):
        return planes
    across, down = _weights(columns, left, right, width), _weights(rows, top, bottom, height)
    return [_resized(_resized(plane, across), down) for plane in planes]


@lru_cache(maxsize=None)
def _picture(name):
    return read_png((PICTURES / f"{name}.png").read_bytes())


def _gray(name):
    picture = _picture(name)
    line = picture.width * 4
    return [[value / 255 for value in picture.pixels[y * line:(y + 1) * line:4]] for y in range(picture.height)]


def _fitted(main, box):
    """The box for the whole logo that puts its solid part in the middle of another box."""
    seen = [bytes(255 if a >= SOLID else 0 for a in main.pixels[y * SIDE * 4 + 3:(y + 1) * SIDE * 4:4]) for y in range(SIDE)]
    rows = [y for y, row in enumerate(seen) if any(row)]
    if not rows:
        return box
    left, right = min(row.find(255) for row in seen if any(row)), max(row.rfind(255) for row in seen) + 1
    top, bottom = rows[0], rows[-1] + 1
    scale = min((box[2] - box[0]) / (right - left), (box[3] - box[1]) / (bottom - top))
    x, y = (box[0] + box[2] - (left + right) * scale) / 2, (box[1] + box[3] - (top + bottom) * scale) / 2
    return x, y, x + SIDE * scale, y + SIDE * scale


def _small_back(rgb, mask):
    """The bar behind the small logo: the color, with ice scratches in hard light."""
    ice, planes = _gray("small_ice"), []
    for value in reversed(rgb):
        base = value / 255
        planes.append([[(base + ((2 * base * s if s < 0.5 else 1 - 2 * (1 - base) * (1 - s)) - base) * ICE) * m
                        for s, m in zip(line, over)] for line, over in zip(ice, mask)])
    return [*planes, mask]


def view(zoom=100, across=0, down=0):
    """How the small logo is placed, all in percent: its size, and how far it is moved right and down, of its own size."""
    if any(type(value) is not int for value in (zoom, across, down)) or not (
            100 <= zoom <= MOST_ZOOM and -50 <= across <= 50 and -50 <= down <= 50):
        raise ValueError
    return zoom, across, down


def _zoomed(box, zoom, across, down):
    """A box made larger around its middle, and moved."""
    left, top, right, bottom = box
    width, height = (right - left) * zoom / 100, (bottom - top) * zoom / 100
    x, y = (left + right - width) / 2 + width * across / 100, (top + bottom - height) / 2 + height * down / 100
    return x, y, x + width, y + height


def make(key, main, background, placed=(100, 0, 0)):
    """One of the logos from the main one. `background` is the color behind the small one, and `placed` how it's placed."""
    if key == MAIN:
        return main
    recipe = RECIPES[key]
    box = _fitted(main, recipe.box) if recipe.fit else _zoomed(recipe.box, *placed) if key == SMALL else recipe.box
    planes = _placed(_planes(main), box, recipe.width, recipe.height)
    mask = _gray(recipe.mask) if recipe.mask else None
    if mask or recipe.opacity < 1:
        mask = mask or [[1.0] * recipe.width] * recipe.height
        planes = [[[c * m * recipe.opacity for c, m in zip(row, over)] for row, over in zip(plane, mask)] for plane in planes]
    back = _small_back(background, mask) if key == SMALL else _planes(_picture(recipe.back)) if recipe.back else None
    if back:
        alpha = planes[3]
        planes = [[[c + b * (1 - a) for c, b, a in zip(*rows)] for rows in zip(plane, behind, alpha)]
                  for plane, behind in zip(planes, back)]
    return _texture(planes, recipe.width, recipe.height)


def make_all(main, background):
    return {key: make(key, main, background) for key in (MAIN, *RECIPES)}
