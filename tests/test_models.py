import struct
import tempfile
import unittest
from pathlib import Path

from editor import models


def rx2(corners, strip, helmet=False):
    """corners: (position, direction in 10-bit parts, place on the texture from 0 to 65535). Helmets have larger
    corners, with their place on the texture as fractions."""
    out = bytearray(0x800)
    out[:7] = models.MAGIC
    table, layout, index = 0x2A4, 0x14C, 0x1DC
    out[layout + 9] = 36 if helmet else 32
    struct.pack_into(">3I", out, layout + 0x10, 0, 0x001A2360, 1)
    struct.pack_into(">3I", out, layout + 0x1C, 16, 0x002C235F if helmet else 0x002C2059, 0x50006)
    points = b"".join(struct.pack(">4eIIee16x" if helmet else ">4eIIHH12x", *position, 0, sum((v & 1023) << 10 * i for i, v in enumerate(facing)), 0, *place)
                      for position, facing, place in corners)
    order = struct.pack(f">{len(strip)}H", *strip)
    entries = [(layout, models.LAYOUT, 0x58), (0, models.BUFFER, len(points)), (len(points), models.BUFFER, len(order) + 2),
               (index, models.INDEX_BUFFER, 0x24)]
    struct.pack_into(">I", out, 0x20, len(entries))
    struct.pack_into(">I", out, 0x30, table)
    struct.pack_into(">I", out, 0x44, len(out))
    struct.pack_into(">I", out, index + 0x20, len(strip))
    for i, (at, kind, size) in enumerate(entries):
        struct.pack_into(">6I", out, table + i * 24, at, 0, size, 4, 0, kind)
    return bytes(out) + points + order + b"\0\0"


SQUARE = [((x, y, 0.5), (0, -511, 511), (x * 65535, y * 65535)) for x in (0, 1) for y in (0, 1)]


def ps3(pieces=1):
    """A square of two triangles, 0 1 2 and 2 1 3. The second keeps two corners of the first. A larger model has
    several pieces, here each one to the right of the last."""
    order = struct.pack(">HHHBx", 0, 0, 1, 1) + bytes([0b00000000, 0b11010000]) + bytes(5)
    corners = b"".join(struct.pack(">3H6x", x * 16384, y * 16384, 8192) for x in (0, 1) for y in (0, 1))
    places = b"".join(struct.pack(">2e", x, y) for x in (0, 1) for y in (0, 1))
    part, table = 0x270, 0x700
    out = bytearray(0x800)
    out[:7] = models.PS3_MAGIC
    struct.pack_into(">I", out, 0x20, 1)
    struct.pack_into(">I", out, 0x30, table)
    struct.pack_into(">I", out, 0x44, len(out))
    struct.pack_into(">6I", out, table, part, 0, 0, 16, 7, models.PS3_PART)
    struct.pack_into(">I", out, part + 8, pieces)
    for i in range(pieces):
        about = part + 0x10 + i * 0x60
        struct.pack_into(">HH", out, about + 0x08, 4, 6)
        struct.pack_into(">H", out, about + 0x14, len(order))
        struct.pack_into(">H", out, about + 0x1C, len(corners))
        body = order + corners + struct.pack(">3i", 16384 * (i + 1), 0, -8192) + bytes(0x34)
        at = part + 0x10 + pieces * 0x90 + i * len(body)
        out[at:at + len(body)] = body
    return bytes(out) + places * pieces


class ModelTest(unittest.TestCase):
    def test_corners_and_triangles(self):
        corners, triangles = models.read(rx2(SQUARE, [0, 1, 2, 3, 0xFFFF, 3, 2, 1, 0xFFFF, 0, 0, 1]))
        self.assertEqual(list(corners[-8:]), [1, 1, 0.5, 0, -1, 1, 1, 1])
        # Every second triangle of a strip runs the other way, and one with a repeated corner is no triangle.
        self.assertEqual(list(triangles), [0, 1, 2, 2, 1, 3, 3, 2, 1])

    def test_other_files(self):
        good = rx2(SQUARE, [0, 1, 2])
        for data in (b"", b"RIFF" + bytes(200), good[:0x300], good[:-12], rx2(SQUARE, [0, 1, 9])):
            self.assertRaises(models.ModelError, models.read, data)

    def test_ps3(self):
        corners, triangles = models.read(ps3())
        self.assertEqual(list(triangles), [0, 1, 2, 2, 1, 3])
        self.assertEqual(list(corners[-8:]), [2, 1, 0, 0, 0, -1, 1, 1])
        self.assertRaises(models.ModelError, models.read, ps3()[:0x300])
        self.assertRaises(models.ModelError, models.read, ps3()[:-4])

    def test_ps3_in_pieces(self):
        corners, triangles = models.read(ps3(3))
        self.assertEqual(list(triangles), [n + i * 4 for i in range(3) for n in (0, 1, 2, 2, 1, 3)])
        self.assertEqual([list(corners[i * 32 - 8:i * 32]) for i in (1, 2, 3)],
                         [[x, 1, 0, 0, 0, -1, 1, 1] for x in (2, 3, 4)])

    def test_helmets(self):
        corners, triangles = models.read(rx2([(spot, way, (0.25, 1)) for spot, way, _ in SQUARE], [0, 1, 2], helmet=True))
        self.assertEqual((len(corners), list(corners[6:8]), list(triangles)), (32, [0.25, 1], [0, 1, 2]))

    def test_one_glove_of_the_pair(self):
        spots = [(-2, 0, 0), (-2, 1, 0), (-1, 0, 0), (1, 0, 0), (2, 1, 0), (2, 0, 0)]
        data = rx2([(spot, (0, 0, 511), (0, 0)) for spot in spots], [0, 1, 2, 0xFFFF, 3, 4, 5])
        for side, first in ((0, 1), (1, -2)):
            count, packed = models.pack(data, side)
            self.assertEqual((count, struct.unpack_from("<f", packed)[0], packed[-6:]), (3, first, struct.pack("<3H", 0, 1, 2)))

    def test_folder(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home) / models.FOLDER
            (folder / "goalie").mkdir(parents=True)
            (folder / "player").mkdir()
            for name in ("helmet_110_2", "helmet_6_2", "helmet_6_3", "playerskate_2"):
                (folder / "player" / f"{name}.rx2").write_bytes(rx2(SQUARE, [0, 1, 2]))
            folder /= "goalie"
            (folder / "goaliepad_0.rx2").write_bytes(rx2(SQUARE, [0, 1, 2]))
            (folder / "blocker_1_0.rx2").write_bytes(b"broken")
            (folder / "goaliestick_0_2.rx2").write_bytes(rx2(SQUARE, [0, 1, 2]))
            (folder / "helmet_3_2.rx2").write_bytes(rx2(SQUARE, [0, 1, 2]))
            (folder / "cage_6_0_2.rx2").write_bytes(rx2(SQUARE, [0, 1, 2]))
            self.assertEqual(models.available(Path(home)), [
                "pads", "blocker_1", "stick", "mask_3", "cage_6", "helmet_6", "helmet_110", "skates"])
            count, data = models.packed("pads", home=Path(home))
            self.assertEqual((count, len(data)), (4, 4 * 32 + 3 * 2))
            self.assertIsNotNone(models.packed("helmet", 110, Path(home)))
            self.assertIsNotNone(models.packed("cage", 6, Path(home)))
            self.assertIsNone(models.packed("helmet", 3, Path(home)))
            self.assertIsNone(models.packed("helmet", 7, Path(home)))
            self.assertIsNone(models.packed("blocker", 1, Path(home)))
            self.assertIsNone(models.packed("trapper", 0, Path(home)))
            self.assertIsNone(models.packed("skate", 0, Path(home)))


if __name__ == "__main__":
    unittest.main()
