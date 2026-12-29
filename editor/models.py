"""Reads the game's Xbox 360 models (.rx2) of goalie gear, for the 3D preview.

They sit beside the editor in equipment models/goalie: goaliepad_0.rx2, and one blocker and
trapper for each hand, such as blocker_0_0.rx2 and blocker_1_0.rx2.
"""

import struct
import sys
from array import array

from .gear import HOME

FOLDER = "equipment models/goalie"
FILES = {"pads": "goaliepad_0", "blocker": "blocker_{}_0", "trapper": "trapper_{}_0"}
MAGIC = b"\x89RW4xb2"
# What an entry in the file's table holds.
BUFFER, LAYOUT, INDEX_BUFFER = 0x00010031, 0x00020004, 0x00020007
STRIDE = 32  # bytes for each corner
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
        return _read(data)
    except (struct.error, IndexError) as ex:
        raise ModelError("damaged") from ex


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
    if len(buffers) != 2 or layout is None or strip is None or data[layout + 9] != STRIDE:
        raise ModelError("another kind of model")
    (corner_start, corner_size), (index_start, index_size) = buffers
    corners = array("f")
    for at in range(corner_start, corner_start + corner_size // STRIDE * STRIDE, STRIDE):
        x, y, z, _, facing, _, u, v = struct.unpack_from(">4eIIHH", data, at)
        # Places on the texture run from 0 to 1 over all 16 bits, though the file calls them signed.
        corners.extend((x, y, z, *(_signed(facing, shift) for shift in (0, 10, 20)), u / 65535, v / 65535))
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


def packed(kind, side=0, home=HOME):
    """(number of corners, the corners and triangles as little-endian bytes), or None if there is no model."""
    if kind not in FILES:
        return None
    try:
        corners, triangles = read((home / FOLDER / f"{FILES[kind].format(side)}.rx2").read_bytes())
    except (OSError, ModelError):
        return None
    if sys.byteorder == "big":
        corners.byteswap()
        triangles.byteswap()
    return len(corners) // 8, corners.tobytes() + triangles.tobytes()


def available(home=HOME):
    """The gear there is a model of: "pads", "blocker_0", "blocker_1" and so on."""
    return [kind if kind == "pads" else f"{kind}_{side}" for kind in FILES for side in ((0,) if kind == "pads" else (0, 1))
            if (home / FOLDER / f"{FILES[kind].format(side)}.rx2").is_file()]
