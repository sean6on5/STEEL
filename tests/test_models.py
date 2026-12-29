import struct
import tempfile
import unittest
from pathlib import Path

from editor import models


def rx2(corners, strip):
    """corners: (position, direction in 10-bit parts, place on the texture from 0 to 65535)."""
    out = bytearray(0x800)
    out[:7] = models.MAGIC
    table, layout, index = 0x2A4, 0x14C, 0x1DC
    out[layout + 9] = models.STRIDE
    points = b"".join(struct.pack(">4eIIHH12x", *position, 0, sum((v & 1023) << 10 * i for i, v in enumerate(facing)), 0, *place)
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

    def test_folder(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home) / models.FOLDER
            folder.mkdir(parents=True)
            (folder / "goaliepad_0.rx2").write_bytes(rx2(SQUARE, [0, 1, 2]))
            (folder / "blocker_1_0.rx2").write_bytes(b"broken")
            self.assertEqual(models.available(Path(home)), ["pads", "blocker_1"])
            count, data = models.packed("pads", home=Path(home))
            self.assertEqual((count, len(data)), (4, 4 * 32 + 3 * 2))
            self.assertIsNone(models.packed("blocker", 1, Path(home)))
            self.assertIsNone(models.packed("trapper", 0, Path(home)))
            self.assertIsNone(models.packed("skate", 0, Path(home)))


if __name__ == "__main__":
    unittest.main()
