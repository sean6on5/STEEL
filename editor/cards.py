"""Makes a player's card out of a photo, the way run.py in the HeadshotTool folder does.

The large picture shows the photo filling its frame, with the edges cut off that don't fit and a gradient over it. The
small one shows all of the photo, with white beside it. The gradient is that folder's, and is in editor/cards. Sizes,
rounding and mixing are those of the Pillow library that run.py uses, so the pictures come out the same.
"""

import math
from collections import namedtuple
from functools import lru_cache
from operator import mul
from pathlib import Path

from . import dxt, logos
from .images import ImageError, Texture

GRADIENT = Path(__file__).parent / "cards" / "gradient.png"
LARGEST = 2048  # of a photo, on either side
LARGE, SMALL = "playerheads", "playerheadssmall"  # the folders the pictures go in
EMPTY = b"\xff\xff\xff\0"  # around the photo

# `box` is where the photo goes: left, top, width, height.
Frame = namedtuple("Frame", "width height box fill gradient")
FRAMES = {
    LARGE: Frame(512, 512, (146, 2, 174, 248), True, True),
    SMALL: Frame(256, 128, (62, 0, 89, 128), False, False),
}


def photo(width, height, pixels):
    """A photo from RGBA bytes."""
    if not (type(width) is type(height) is int and 0 < width <= LARGEST and 0 < height <= LARGEST
            and len(pixels) == width * height * 4):
        raise ImageError("That photo can't be used.")
    if not any(pixels[3::4]):
        raise ImageError("That photo is empty.")
    return width, height, pixels


def make(which, photo):
    """One of a card's two pictures, in DXT5 as the game has it."""
    width, height, pixels = photo
    frame = FRAMES[which]
    left, top, across, down = frame.box
    scale = (max if frame.fill else min)(across / width, down / height)
    wide, high = max(1, int(width * scale)), max(1, int(height * scale))
    if frame.fill:
        # What sticks out is cut off, the same amount on both sides.
        planes = _resized(photo, wide, high, ((wide - across) // 2, (high - down) // 2, across, down))
        x, y, back = left, top, 0
    else:
        planes = _resized(photo, wide, high, (0, 0, wide, high))
        x, y, back = left + (across - wide) // 2, top + (down - high) // 2, 255
    out = [bytearray(EMPTY * frame.width) for _ in range(frame.height)]
    for row in range(top, top + down):
        out[row][left * 4:(left + across) * 4] = bytes((back,)) * (across * 4)
    for row, lines in enumerate(zip(*planes), y):
        line, alpha = out[row], lines[3]
        for i, values in enumerate(lines):
            line[x * 4 + i:(x + len(values)) * 4 + i:4] = bytes([_mixed(v, back, a) for v, a in zip(values, alpha)])
    if not frame.fill and min(map(min, planes[3])) < 255:
        # The finished frame is laid over an empty one by its own alpha.
        for row in range(top, top + down):
            line = out[row]
            for at in range(left * 4, (left + across) * 4, 4):
                line[at:at + 4] = bytes(_mixed(v, 0, line[at + 3]) for v in line[at:at + 4])
    if frame.gradient:
        for line, over in zip(out, _gradient()):
            for at, color in over:
                line[at:at + 4] = _over(line[at:at + 4], color)
    whole = bytearray(b"".join(out))
    whole[0::4], whole[2::4] = whole[2::4], whole[0::4]
    return dxt.converted(Texture("BGRA", frame.width, frame.height, bytes(whole)), "DXT5")


def _divided(value):
    """A product of two bytes as a byte again."""
    value += 128
    return (value >> 8) + value >> 8


def _mixed(value, back, alpha):
    return value if alpha == 255 else _divided(value * alpha + back * (255 - alpha))


@lru_cache(maxsize=None)
def _gradient():
    """For each line, [(where, RGBA)] of the pixels that aren't empty."""
    picture = logos.read_png(GRADIENT.read_bytes())
    line, found = picture.width * 4, []
    for y in range(picture.height):
        row = bytearray(picture.pixels[y * line:(y + 1) * line])
        row[0::4], row[2::4] = row[2::4], row[0::4]
        found.append([(at, bytes(row[at:at + 4])) for at in range(0, line, 4) if row[at + 3]])
    return found


def _over(under, color):
    """One RGBA color on top of another."""
    alpha, below = color[3], under[3]
    whole = alpha * 255 + below * (255 - alpha)
    part = alpha * 255 / whole
    return bytes((*(int(c * part + u * (1 - part) + 0.5) for c, u in zip(color[:3], under)), _divided(whole)))


# ── Resizing ───────────────────────────────────────────────────────────────

def _weights(size, count, first, some):
    """For `some` of the `count` new pixels, from `first` on: the old pixel each starts from, and how much of that one
    and the next ones it gets."""
    scale = size / count
    wide = 3 * max(1.0, scale)
    found = []
    for i in range(first, first + some):
        middle = (i + 0.5) * scale
        start, end = max(0, int(middle - wide + 0.5)), min(size, int(middle + wide + 0.5))
        amounts = [logos._lanczos((at + 0.5 - middle) * 3 / wide) for at in range(start, end)]
        whole = sum(amounts)
        found.append((start, [a / whole for a in amounts]))
    return found


def _passed(rows, weights):
    """Rows of another width. Each comes out as a column."""
    return list(zip(*[[min(255, max(0, math.floor(sum(map(mul, row[at:at + len(some)], some)) + 0.5))) for at, some in weights]
                      for row in rows]))


def _resized(photo, wide, high, part):
    """The red, green, blue and alpha rows of a `part` (left, top, width, height) of the photo in another size."""
    width, height, pixels = photo
    left, top, across, down = part
    columns, lines = _weights(width, wide, left, across), _weights(height, high, top, down)
    line = width * 4
    rows = [pixels[y * line:(y + 1) * line] for y in range(height)]
    solid = min(pixels[3::4]) == 255
    planes = [[row[i::4] for row in rows] for i in range(4)]
    if not solid:
        # Colors count for as much as they can be seen.
        planes[:3] = [[bytes([_divided(v * a) for v, a in zip(row, see)]) for row, see in zip(plane, planes[3])] for plane in planes[:3]]
    made = [_passed(_passed(plane, columns), lines) for plane in planes[:3 if solid else 4]]
    if solid:
        return [*made, [[255] * across] * down]
    see = made[3]
    return [*([[v if a in (0, 255) else min(255, 255 * v // a) for v, a in zip(row, over)] for row, over in zip(plane, see)]
              for plane in made[:3]), see]
