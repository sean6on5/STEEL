import tempfile
import unittest
from pathlib import Path

from editor import images, namemaps, rpsgl
from editor.gamefiles import GameFiles
from editor.images import ImageError, Texture
from tests.test_teamart import packed

PATH = "rendering/jersey/name_1_{}_0_cm"


def drawn(side, *areas):
    """A map drawn as text would be: [(kind, x, y, w, h)]"""
    alpha = bytearray(b"\xff") * side * side
    for kind, x, y, w, h in areas:
        for line in range(y, y + h):
            alpha[line * side + x:line * side + x + w] = bytes([kind]) * w
    return alpha


def picture(alpha, side):
    pixels = bytearray(b"\xff") * side * side * 4
    pixels[3::4] = alpha
    return images.shrunk(Texture("BGRA", side, side, bytes(pixels)))


def file(name, alpha, side=64):
    """A .rpsgl with a map. The game's are uncompressed, unlike what rpsgl.single makes."""
    data = bytearray(rpsgl.single(name, packed("DXT1", side, side)))
    order = rpsgl.FIRST + 0x20
    data[order:order + 4], data[order + 8:order + 12] = b"\0\0\x60\x07", b"\0\0\x80\x35"
    # The texture says its pixels are uncompressed now, so replace() writes them that way.
    return rpsgl.replace(bytes(data), rpsgl.textures(data)[0].index, picture(alpha, side))


class NameMapTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.mod, self.original = Path(folder.name) / "mod", Path(folder.name) / "original"
        for root in (self.mod, self.original):
            (root / "rendering/jersey").mkdir(parents=True)
        self.old = drawn(64, (1, 20, 4, 24, 12), (0, 22, 18, 20, 4), (2, 10, 30, 6, 8), (5, 40, 40, 6, 6))
        (self.original / f"{PATH.format(4)}.rpsgl").write_bytes(file("name_1_4_0_cm", self.old))
        self.game = GameFiles(self.mod, self.original)

    def alpha(self, number=4):
        data = (self.mod / f"{PATH.format(number)}.rpsgl").read_bytes()
        found = rpsgl.picture(data, rpsgl.textures(data)[0].index)
        self.assertEqual(set(found.pixels[0::4] + found.pixels[1::4] + found.pixels[2::4]), {255})
        self.assertEqual(len(found.copies), 6)
        return found.pixels[3::4]

    def boxes(self, number=4):
        page = namemaps.read(self.game, [1, number, 0])
        return page, [{key: a[key] for key in ("kind", "x", "y", "w", "h")} for a in page["areas"]]

    def test_nothing_changes_without_a_change(self):
        page, boxes = self.boxes()
        self.assertEqual([tuple(b.values()) for b in boxes], [(0, 22, 18, 20, 4), (1, 20, 4, 24, 12), (2, 10, 30, 6, 8), (5, 40, 40, 6, 6)])
        self.assertEqual({a["rows"] for a in page["areas"]}, {None})
        namemaps.write(self.game, [1, 4, 0], page["stamp"], boxes)
        self.assertEqual(self.alpha(), bytes(self.old))

    def test_areas_move_and_the_old_place_is_cleared(self):
        page, boxes = self.boxes()
        boxes[1].update(x=0, y=0, w=64, h=10)
        path, replaced, made_from = namemaps.write(self.game, [1, 4, 0], page["stamp"], boxes[1:2])
        self.assertEqual((Path(path).name, replaced, made_from), ("name_1_4_0_cm.rpsgl", False, None))
        self.assertEqual(self.alpha(), bytes(drawn(64, (1, 0, 0, 64, 10))))

    def test_everything_can_be_off(self):
        page, _ = self.boxes()
        namemaps.write(self.game, [1, 4, 0], page["stamp"], [])
        self.assertEqual(self.alpha(), b"\xff" * 64 * 64)
        self.assertEqual(namemaps.read(GameFiles(self.mod, self.original), [1, 4, 0])["areas"], [])

    def test_a_jersey_without_a_map_starts_from_the_closest(self):
        page, boxes = self.boxes(230)
        self.assertEqual(page["from"], "1_4_0")
        namemaps.write(self.game, [1, 230, 0], page["stamp"], boxes)
        data = (self.mod / f"{PATH.format(230)}.rpsgl").read_bytes()
        self.assertEqual(rpsgl.textures(data)[0].name, "name_1_230_0_cm")
        self.assertEqual(self.alpha(230), bytes(self.old))

    def test_wrong_areas_change_nothing(self):
        page, boxes = self.boxes()
        for change in ({"x": -1}, {"x": 60}, {"w": 0}, {"kind": 4}, {"y": 1.5}, {"shape": 9}, {"kind": True}):
            with self.assertRaises(ValueError, msg=change):
                namemaps.write(self.game, [1, 4, 0], page["stamp"], [{**boxes[1], **change}])
        with self.assertRaisesRegex(ImageError, "changed since"):
            namemaps.write(self.game, [1, 4, 0], "other", boxes)
        self.assertEqual(list((self.mod / "rendering/jersey").iterdir()), [])

    def test_a_curved_name_keeps_its_shape(self):
        # Wide at the top and with a gap below, like the arched names in the game.
        alpha = drawn(64, (0, 10, 10, 40, 4), (0, 10, 14, 10, 6), (0, 40, 14, 10, 6), (1, 24, 16, 12, 12))
        alpha[9 * 64 + 10:9 * 64 + 50] = bytes([128]) * 40  # a soft edge
        alpha[8 * 64 + 60] = 3  # which can look like something else
        found = namemaps.areas(picture(alpha, 64))
        self.assertEqual([(a.kind, a.x, a.y, a.w, a.h, namemaps.is_plain(a)) for a in found], [(0, 10, 10, 40, 10, False), (1, 24, 16, 12, 12, True)])
        name = namemaps.moved(found[0], 2, 30, 40, 10)
        self.assertEqual(name.rows, [[(0, 40)]] * 4 + [[(0, 10), (30, 40)]] * 6)
        half = namemaps.moved(found[0], 2, 30, 20, 5)
        self.assertEqual(half.rows, [[(0, 20)]] * 2 + [[(0, 5), (15, 20)]] * 3)
        self.assertEqual(namemaps.areas(namemaps.draw(64, 64, [half])), [half])

    def test_letters_are_found_by_their_cell(self):
        side, clear = 256, bytes(4)
        lines = [bytearray(clear * side) for _ in range(side)]

        def box(x, y, w, h):
            for line in lines[y:y + h]:
                line[x * 4:(x + w) * 4] = b"\xff" * w * 4
        for i in range(12):
            box(4 + i * 16, 2, 8, 18)
        for i in range(7):
            box(4 + i * 16, 26, 8, 18)
        for x, y in ((202, 2), (228, 2), (244, 2), (122, 26), (148, 26), (164, 26), (180, 26)):  # M and W are wide
            box(x, y, 12 if x in (202, 122) else 8, 18)
        box(12 * 16 + 2, 2, 3, 5)  # the apostrophe
        box(4, 2, 8, 42)  # A and P touch
        for i in range(10):
            box(4 + i % 5 * 40, 58 + i // 5 * 64, 24, 60)
            box(4 + i * 24, 186, 14, 34)
        box(4, 70, 60, 5)  # so do 0 and 1
        box(212, 42, 36, 52)
        box(212, 98, 36, 52)
        found = namemaps.letters(Texture("BGRA", side, side, b"".join(lines)))
        self.assertEqual(len(found), 48)
        for name, place in {"B": (20, 2, 8, 18), "M": (202, 2, 12, 18), "W": (122, 26, 12, 18), "Z": (180, 26, 8, 18), "7": (84, 122, 24, 60),
                            "0": (4, 58, 36, 60), "small9": (220, 186, 14, 34), "patchA": (212, 98, 36, 52)}.items():
            self.assertEqual([v * side for v in found[name]], list(place), name)
        self.assertEqual(namemaps.letters(Texture("BGRA", side, side, clear * side * side)), {})


if __name__ == "__main__":
    unittest.main()
