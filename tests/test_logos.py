import struct
import unittest
import zlib

from editor import images, logos, masks
from editor.images import ImageError, Texture

BLUE = (1, 31, 201)


def png(width, height, kind, bits, lines, *extra):
    def chunk(name, body):
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, bits, kind, 0, 0, 0))
            + b"".join(chunk(*one) for one in extra) + chunk(b"IDAT", zlib.compress(b"".join(lines))) + chunk(b"IEND", b""))


def square(side=256, edge=64, color=(0, 0, 255, 255)):
    """A solid square in the middle of an empty picture. The color is BGRA."""
    empty, line = bytes(side * 4), bytes(edge * 4) + bytes(color) * (side - 2 * edge) + bytes(edge * 4)
    return Texture("BGRA", side, side, empty * edge + line * (side - 2 * edge) + empty * edge)


def pixel(texture, x, y):
    return tuple(texture.pixels[(y * texture.width + x) * 4:][:4])


class LogosTest(unittest.TestCase):
    def test_reads_every_filter(self):
        rows = [bytes([10, 20, 30, 255, 40, 50, 60, 128]), bytes([12, 25, 33, 200, 44, 41, 70, 90])]
        above, left = rows[0], bytes(4) + rows[1][:4]
        corner = bytes(4) + rows[0][:4]

        def paeth(a, b, c):
            return min((a, b, c), key=lambda one: abs(a + b - c - one))
        guesses = {0: bytes(8), 1: left, 2: above, 3: bytes(a + b >> 1 for a, b in zip(left, above)),
                   4: bytes(map(paeth, left, above, corner))}
        for way, guess in guesses.items():
            second = bytes([way]) + bytes(v - g & 255 for v, g in zip(rows[1], guess))
            picture = logos.read_png(png(2, 2, 6, 8, [b"\0" + rows[0], second]))
            self.assertEqual(b"".join(images.rows(picture)), b"".join(rows), way)

    def test_reads_other_sorts_of_png(self):
        palette = logos.read_png(png(3, 1, 3, 2, [b"\0" + bytes([0b00011000])], (b"PLTE", bytes([1, 2, 3, 4, 5, 6, 7, 8, 9])), (b"tRNS", b"\0")))
        self.assertEqual(images.rows(palette)[0], bytes([1, 2, 3, 0, 4, 5, 6, 255, 7, 8, 9, 255]))
        gray = logos.read_png(png(1, 1, 4, 8, [b"\0" + bytes([9, 77])]))
        self.assertEqual(images.rows(gray)[0], bytes([9, 9, 9, 77]))
        deep = logos.read_png(png(1, 1, 6, 16, [b"\0" + bytes([9, 1, 8, 1, 7, 1, 200, 1])]))
        self.assertEqual(images.rows(deep)[0], bytes([9, 8, 7, 200]))
        for bad in (png(2, 2, 6, 8, [b"\0" * 9]), png(1, 1, 6, 8, [b"\0" * 5])[:30], png(1, 1, 6, 8, [b"\x09" * 5]), png(9999, 1, 6, 8, [])):
            with self.assertRaises(ImageError):
                logos.read_png(bad)

    def test_what_can_be_the_main_logo(self):
        main = square()
        for data in (images.png(images.rows(main)), masks.to_dds(main)):
            self.assertEqual(logos.read(data).pixels, main.pixels)
        small = logos.read(images.png(images.rows(square(64, 16))))
        self.assertEqual((small.width, small.height, pixel(small, 128, 128), pixel(small, 20, 20)), (256, 256, (0, 0, 255, 255), (0, 0, 0, 0)))
        for texture, message in ((square(color=(0, 0, 0, 0)), "empty"), (square(edge=0), "transparent")):
            with self.assertRaisesRegex(ImageError, message):
                logos.read(masks.to_dds(texture))
        with self.assertRaisesRegex(ImageError, "PNG or DDS"):
            logos.read(b"BM")

    def test_makes_every_logo(self):
        main = square()
        made = logos.make_all(main, BLUE)
        self.assertEqual({key: (one.width, one.height) for key, one in made.items()}, {
            "logomain": (256, 256), "logowide": (256, 256), "logosmall": (128, 64), "logocalendar": (128, 128),
            "logodynasty": (128, 128), "logoreflection": (256, 512), "logosocial": (128, 128)})
        self.assertEqual(made["logomain"].pixels, main.pixels)
        # The middle of the square, where each template puts it.
        for key, spot in {"logowide": (135, 135), "logosmall": (64, 32), "logocalendar": (44, 35), "logodynasty": (65, 64),
                          "logoreflection": (127, 128), "logosocial": (39, 30)}.items():
            blue, green, red, alpha = pixel(made[key], *spot)
            self.assertTrue(red > 245 and blue < 12 and green < 12 and alpha > 230, (key, blue, green, red, alpha))
        self.assertEqual(pixel(made["logoreflection"], 128, 400)[3], 0)
        # The small logo has its own background with round corners, and the social one the game's frame.
        self.assertEqual((pixel(made["logosmall"], 0, 0)[3], pixel(made["logosmall"], 7, 9)[3] < 255), (0, True))
        blue, green, red, alpha = pixel(made["logosmall"], 12, 40)
        self.assertTrue(alpha == 255 and blue > red + 40, (blue, green, red, alpha))
        self.assertEqual(pixel(made["logosocial"], 60, 70), pixel(logos._picture("social_back"), 60, 70))

    def test_the_wide_logo_fades_from_its_middle(self):
        wide = logos.make("logowide", square(), BLUE)
        self.assertLess(pixel(wide, 66, 66)[3], pixel(wide, 135, 135)[3])

    def test_the_social_logo_fits_whatever_room_the_main_one_has_around_it(self):
        edges = [logos._fitted(square(edge=edge), (9, 9, 69, 69)) for edge in (20, 100)]
        for edge, (left, _, right, _) in zip((20, 100), edges):
            scale = (right - left) / 256
            self.assertAlmostEqual(left + edge * scale, 9)
            self.assertAlmostEqual(left + (256 - edge) * scale, 69)

    def test_the_small_logo_can_be_zoomed_and_moved(self):
        def reds(*placed):
            small = logos.make("logosmall", square(), BLUE, logos.view(*placed))
            return [x for x in range(128) if pixel(small, x, 32)[2] > 200 and pixel(small, x, 32)[0] < 60]
        self.assertEqual(reds(), reds(100, 0, 0))
        self.assertAlmostEqual(len(reds(200)), 2 * len(reds()), delta=3)
        self.assertGreater(reds(200, 20)[0], reds(200)[0])
        self.assertEqual(len(reds(400)), 114)  # it fills the bar, and stays inside it
        for bad in ((99,), (401,), (150.5,), (True,), (100, 51), (100, 0, -51), ("200",)):
            with self.assertRaises(ValueError):
                logos.view(*bad)

    def test_colors(self):
        self.assertEqual(logos.color("#011fC9"), BLUE)
        for bad in ("011fc9", "#12", None, 5):
            with self.assertRaises(ValueError):
                logos.color(bad)


if __name__ == "__main__":
    unittest.main()
