import struct
import unittest

from editor import dxt, images, masks
from editor.images import Texture

# Two colors, and pixels that use both and the two between them.
COLORS = struct.pack("<HHI", 0xF800, 0x001F, 0x1B1B1B1B)


def seen(texture, alpha=True):
    return b"".join(images.rows(texture, alpha))


def plain(pixels, side=4):
    """An uncompressed picture. pixels: (red, green, blue, alpha) each."""
    return Texture("BGRA", side, side, bytes(v for r, g, b, a in pixels for v in (b, g, r, a)))


class DxtTest(unittest.TestCase):
    def test_colors_stay_as_they_are_between_dxt_formats(self):
        blocks = {"DXT1": COLORS, "DXT3": b"\xff" * 8 + COLORS, "DXT5": b"\xff\xff" + bytes(6) + COLORS}
        for old, block in blocks.items():
            for new, wanted in blocks.items():
                self.assertEqual(dxt.converted(Texture(old, 4, 4, block), new).pixels, wanted)

    def test_colors_in_the_other_order_look_the_same_as_dxt1(self):
        old = Texture("DXT5", 4, 4, b"\xff\xff" + bytes(6) + struct.pack("<HHI", 0x001F, 0xF800, 0x1B1B1B1B))
        for one, other in zip(seen(old), seen(dxt.converted(old, "DXT1"))):
            self.assertLessEqual(abs(one - other), 1)

    def test_see_through_dxt1_stays_see_through(self):
        old = Texture("DXT1", 4, 4, struct.pack("<HHI", 0x001F, 0xF800, 0xFFFFFF55))
        for kind in ("DXT3", "DXT5"):
            new = seen(dxt.converted(old, kind))
            self.assertEqual(new[3::4], b"\xff" * 4 + bytes(12))
            self.assertEqual(new[:4], b"\xff\0\0\xff")

    def test_alpha_between_dxt3_and_dxt5(self):
        steps = plain([(9, 9, 9, i * 17) for i in range(16)])
        three = dxt.converted(steps, "DXT3")
        self.assertEqual(seen(three)[3::4], bytes(i * 17 for i in range(16)))
        for kind, start in (("DXT5", three), ("DXT5", steps)):
            for i, value in enumerate(seen(dxt.converted(start, kind))[3::4]):
                self.assertLessEqual(abs(value - i * 17), 19)

    def test_uncompressed_colors_are_packed_closely(self):
        for pixels in ([(200, 16, 46, 255)] * 16, [(10 * i, 5 * i, 255 - 10 * i, 255) for i in range(16)],
                       [(0, 0, 0, 255)] * 8 + [(255, 255, 255, 255)] * 8, [(0, 0, 0, 255), (255, 255, 255, 255)] * 8):
            for kind in images.BLOCKS:
                new = seen(dxt.converted(plain(pixels), kind))
                self.assertEqual(new[3::4], b"\xff" * 16)
                for one, other in zip(new, (v for pixel in pixels for v in pixel)):
                    self.assertLessEqual(abs(one - other), 30)

    def test_every_smaller_copy_is_converted(self):
        whole = images.shrunk(plain([(200, 16, 46, 255)] * 64, 8))
        new = dxt.converted(whole, "DXT5")
        self.assertEqual([(t.kind, t.width) for t in (new, *new.copies)], [("DXT5", 8), ("DXT5", 4), ("DXT5", 2), ("DXT5", 1)])
        self.assertIs(dxt.converted(new, "DXT5"), new)
        self.assertEqual(dxt.converted(new, "BGRA").kind, "BGRA")

    def test_notes(self):
        solid, clear = (masks.to_dds(plain([(1, 2, 3, alpha)] * 16)) for alpha in (255, 90))
        self.assertIsNone(dxt.note(solid, "BGRA"))
        self.assertEqual(dxt.note(solid, "DXT1"), "Converted from uncompressed 32-bit to DXT1 (BC1).")
        self.assertIn("alpha channel was left out", dxt.note(clear, "DXT1"))
        self.assertNotIn("alpha", dxt.note(clear, "DXT5"))
        five = dxt.converted(images.read(clear), "DXT5")
        self.assertIn("alpha", dxt.note(masks.to_dds(five), "DXT1"))


if __name__ == "__main__":
    unittest.main()
