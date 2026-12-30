"""Reads the game's models of what players wear, for the 3D preview.

They sit beside the editor in equipment models. In goalie are goaliepad_0.rx2, goaliestick_0_2.rx2, and one
blocker and trapper for each hand, such as blocker_0_0.rx2 and blocker_1_0.rx2, and a mask and cage for each
mask style, such as helmet_6_2.rx2 and cage_6_0_2.rx2. In player are glove_0.rx2,
playerstick_0_2.rx2, playerskate_2.rx2, and a model for each helmet, such as helmet_6_2.rx2.
Smaller parts are models of their own, such as the tape on a stick. Those are read from the game's files,
which also works with the PS3's .rpsgl models.
"""

import re
import struct
import sys
from array import array

from .gear import HOME

FOLDER = "equipment models"
# {} is the hand, or the number of the helmet or mask style.
FILES = {
    "pads": "goalie/goaliepad_0", "blocker": "goalie/blocker_{}_0", "trapper": "goalie/trapper_{}_0",
    "stick": "goalie/goaliestick_0_2", "mask": "goalie/helmet_{}_2", "cage": "goalie/cage_{}_0_2",
    "gloves": "player/glove_0", "helmet": "player/helmet_{}_2", "skates": "player/playerskate_2",
    "playerstick": "player/playerstick_{}_2",
}
PAIR = "gloves"  # both are in one model, held far apart
MAGIC = b"\x89RW4xb2"
PS3_MAGIC = b"\x89RW4ps3"
# What an entry in the file's table holds.
BUFFER, LAYOUT, INDEX_BUFFER = 0x00010031, 0x00020004, 0x00020007
PS3_PART = 0x00020050
# How a corner's place on the texture is marked, and the two ways it's stored: whole numbers or fractions.
PLACE_USE = 0x000500
PLACE_KINDS = {0x002C2059: True, 0x002C235F: False}
STOP = 0xFFFF  # ends a strip of triangles


class ModelError(ValueError):
    pass


def _signed(value, shift):
    """One of the three 10-bit parts of a direction, from -1 to 1."""
    part = value >> shift & 1023
    return max(-1.0, (part - 1024 if part & 512 else part) / 511)


def read(data):
    """(corners, triangles). Eight floats for each corner: position, direction and place on the texture."""
    try:
        return _read_ps3(data) if data[:7] == PS3_MAGIC else _read(data)
    except (struct.error, IndexError, OverflowError) as ex:
        raise ModelError("damaged") from ex


def _place(data, layout):
    """Where a corner keeps its place on the texture, and whether as whole numbers or as fractions."""
    for at in range(layout + 0x10, layout + 0x10 + 12 * 8, 12):
        place, kind, use = struct.unpack_from(">3I", data, at)
        if use >> 8 == PLACE_USE and kind in PLACE_KINDS:
            return place, PLACE_KINDS[kind]
    raise ModelError("another kind of model")


def _read(data):
    if data[:7] != MAGIC:
        raise ModelError("not a model")
    count, = struct.unpack_from(">I", data, 0x20)
    table, = struct.unpack_from(">I", data, 0x30)
    start, = struct.unpack_from(">I", data, 0x44)
    entries = [struct.unpack_from(">6I", data, table + i * 24) for i in range(min(count, 256))]
    buffers = [(start + e[0], e[2]) for e in entries if e[5] == BUFFER]
    layout = next((e[0] for e in entries if e[5] == LAYOUT), None)
    strip = next((e[0] for e in entries if e[5] == INDEX_BUFFER), None)
    if len(buffers) != 2 or layout is None or strip is None:
        raise ModelError("another kind of model")
    stride, (place, whole) = data[layout + 9], _place(data, layout)
    (corner_start, corner_size), (index_start, index_size) = buffers
    corners = array("f")
    for at in range(corner_start, corner_start + corner_size // stride * stride, stride):
        x, y, z, _, facing = struct.unpack_from(">4eI", data, at)
        # Places on the texture run from 0 to 1 over all 16 bits, though the file calls them signed.
        u, v = (n / 65535 for n in struct.unpack_from(">HH", data, at + place)) if whole else (
            struct.unpack_from(">ee", data, at + place))
        corners.extend((x, y, z, *(_signed(facing, shift) for shift in (0, 10, 20)), u, v))
    total = len(corners) // 8
    used = min(struct.unpack_from(">I", data, strip + 0x20)[0], index_size // 2)
    triangles, run = array("H"), []
    for corner in struct.unpack_from(f">{used}H", data, index_start):
        if corner == STOP:
            run = []
            continue
        if corner >= total:
            raise ModelError("damaged")
        run.append(corner)
        if len(run) >= 3:
            a, b, c = run[-3:]
            if a != b and b != c and a != c:
                triangles.extend((a, b, c) if len(run) % 2 else (b, a, c))
    return corners, triangles


def _bits(data, at, count, width):
    """`count` numbers of `width` bits each, one after the other."""
    whole = int.from_bytes(data[at:at + (count * width + 7) // 8], "big")
    spare = -count * width % 8
    return [whole >> spare + (count - 1 - i) * width & (1 << width) - 1 for i in range(count)]


# Which two corners of the last triangle the next one keeps. A 3 starts with three other corners instead.
_KEPT = ((0, 2), (2, 1), (1, 0))


def _ps3_triangles(data, at, total):
    """Triangles as Sony's Edge library packs them. One bit for each corner says if it's the next one that wasn't
    used yet or a listed one. Listed ones are stored as the difference from the one eight places before."""
    listed, least, flag_size, width = struct.unpack_from(">HHHB", data, at)
    flags_at = at + 8
    kept_at = flags_at + flag_size
    kept = _bits(data, kept_at, total, 2)
    numbers = []
    for i, more in enumerate(_bits(data, kept_at + (total * 2 + 7) // 8, listed, width)):
        numbers.append(more - least + (numbers[i - 8] if i >= 8 else 0))
    numbers, fresh, order = iter(numbers), iter(range(STOP)), []
    try:
        for flag in _bits(data, flags_at, total + 2 * kept.count(3), 1):
            order.append(next(numbers if flag else fresh))
    except StopIteration:
        raise ModelError("damaged") from None
    order, triangle, triangles = iter(order), (), array("H")
    for how in kept:
        triangle = (next(order), next(order), next(order)) if how == 3 else (
            triangle[_KEPT[how][0]], triangle[_KEPT[how][1]], next(order))
        triangles.extend(triangle)
    return triangles


def _read_ps3(data):
    count, table = struct.unpack_from(">I", data, 0x20)[0], struct.unpack_from(">I", data, 0x30)[0]
    places, = struct.unpack_from(">I", data, 0x44)
    parts = [e[0] for e in (struct.unpack_from(">6I", data, table + i * 24) for i in range(min(count, 256)))
             if e[5] == PS3_PART]
    if len(parts) != 1:
        raise ModelError("another kind of model")
    part, = parts
    # Large models are cut into pieces. The facts about them all come first, then what they're made of.
    pieces, = struct.unpack_from(">I", data, part + 8)
    if not 0 < pieces < 64:
        raise ModelError("another kind of model")
    start = part + 0x10 + pieces * 0x90
    spots, spread, triangles = [], [], array("H")
    for about in range(part + 0x10, part + 0x10 + pieces * 0x60, 0x60):
        total, order = struct.unpack_from(">HH", data, about + 0x08)
        order_size, = struct.unpack_from(">H", data, about + 0x14)
        corner_size, = struct.unpack_from(">H", data, about + 0x1C)
        bones_size, = struct.unpack_from(">H", data, about + 0x40)
        if not total or corner_size < total * 12 or order % 3 or len(spots) + total > STOP:
            raise ModelError("another kind of model")
        own = _ps3_triangles(data, start, order // 3)
        if max(own, default=0) >= total:
            raise ModelError("damaged")
        triangles.extend(n + len(spots) for n in own)
        # Positions count from the piece's own corner, in steps of 1/16384.
        start += order_size
        moved = struct.unpack_from(">3i", data, start + corner_size + bones_size)
        spots += [tuple((v + m) / 16384 for v, m in zip(struct.unpack_from(">3H", data, start + i * 12), moved))
                  for i in range(total)]
        spread += [struct.unpack_from(">2e", data, places + i * 4) for i in range(total)]
        start += corner_size + bones_size + 0x40
        places += (total * 4 + 15) // 16 * 16
    # The way each corner faces is worked out from the triangles around it.
    facing = {}
    for i in range(0, len(triangles), 3):
        a, b, c = (spots[n] for n in triangles[i:i + 3])
        (x, y, z), (u, v, w) = ([q - p for p, q in zip(a, other)] for other in (b, c))
        across = (y * w - z * v, z * u - x * w, x * v - y * u)
        for spot in (a, b, c):
            facing[spot] = tuple(p + q for p, q in zip(facing.get(spot, (0, 0, 0)), across))
    corners = array("f")
    for i, spot in enumerate(spots):
        way = facing.get(spot, (0, 0, 0))
        length = sum(v * v for v in way) ** 0.5 or 1
        corners.extend((*spot, *(v / length for v in way), *spread[i]))
    return corners, triangles


def _one_of_pair(corners, triangles, side):
    """Only the left (0) or right (1) one of a pair. A player's left is where x is above 0."""
    kept, places = array("f"), {}
    chosen = array("H")
    for i in range(0, len(triangles), 3):
        three = triangles[i:i + 3]
        if (corners[three[0] * 8] < 0) != bool(side):
            continue
        for n in three:
            if n not in places:
                places[n] = len(places)
                kept.extend(corners[n * 8:n * 8 + 8])
            chosen.append(places[n])
    return kept, chosen


def packed(kind, which=0, home=HOME):
    """(number of corners, the corners and triangles as little-endian bytes), or None if there is no model.
    `which` is 0 for the left hand and 1 for the right, or the number of a helmet or mask style."""
    if kind not in FILES:
        return None
    try:
        return pack((home / FOLDER / f"{FILES[kind].format(which)}.rx2").read_bytes(), which if kind == PAIR else None)
    except OSError:
        return None


def pack(data, side=None):
    try:
        corners, triangles = read(data)
    except ModelError:
        return None
    if side is not None:
        corners, triangles = _one_of_pair(corners, triangles, side)
    if sys.byteorder == "big":
        corners.byteswap()
        triangles.byteswap()
    return len(corners) // 8, corners.tobytes() + triangles.tobytes()


def available(home=HOME):
    """The gear there is a model of: "pads", "stick", "blocker_0", "helmet_6" and so on."""
    found = []
    for kind, file in FILES.items():
        folder, _, name = file.rpartition("/")
        if "{}" not in name:
            found += [kind] if (home / FOLDER / f"{file}.rx2").is_file() else []
            continue
        shape = re.compile(re.escape(name).replace(r"\{\}", r"(\d+)") + r"\.rx2")
        try:
            names = [path.name for path in (home / FOLDER / folder).iterdir()]
        except OSError:
            continue
        found += [f"{kind}_{n}" for n in sorted(int(m[1]) for m in map(shape.fullmatch, names) if m)]
    return found
