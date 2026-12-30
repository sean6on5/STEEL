import tempfile
import unittest
from pathlib import Path

from editor import archives, cards, images, menuart
from editor.gamefiles import ART, FolderError, GameFiles
from editor.images import ImageError
from tests.test_archives import bigf
from tests.test_gamefiles import dds

LARGE, SMALL = f"{ART}/playerheads", f"{ART}/playerheadssmall"
RED, BLUE, WHITE = (255, 0, 0, 255), (0, 0, 255, 255), (255, 255, 255, 255)


def photo(width, height, color=RED):
    return cards.photo(width, height, bytes(color) * (width * height))


def pixels(texture):
    lines = images.rows(texture)
    return lambda x, y: tuple(lines[y][x * 4:x * 4 + 4])


def big(name="1950", **more):
    return bigf({"0": b"Apt Data", name: dds(4, 4, [BLUE] * 16), "sg2": b"", "1": b"Apt constant", **more})


class CardPictureTest(unittest.TestCase):
    def test_the_large_one_fills_its_frame_under_the_gradient(self):
        # Blue at the sides of a photo that is too wide, which is cut off.
        line = bytes(BLUE) * 100 + bytes(RED) * 174 + bytes(BLUE) * 100
        made = cards.make(cards.LARGE, cards.photo(374, 248, line * 248))
        self.assertEqual((made.kind, made.width, made.height, made.copies), ("DXT5", 512, 512, []))
        at = pixels(made)
        self.assertEqual((at(145, 100)[3], at(320, 100)[3], at(230, 251)[3]), (0, 0, 0))
        red, green, blue, alpha = at(230, 110)
        self.assertTrue(red > 245 and not green and not blue and alpha == 255, at(230, 110))
        self.assertLess(at(150, 240)[0], 200)  # darker at the edge
        self.assertEqual(at(150, 240)[2], 0)

    def test_the_small_one_shows_all_of_it_on_white(self):
        made = cards.make(cards.SMALL, photo(50, 200))
        self.assertEqual((made.kind, made.width, made.height), ("DXT5", 256, 128))
        at = pixels(made)
        self.assertEqual((at(106, 2), at(106, 125), at(70, 64), at(145, 64), at(20, 64)[3]), (RED, RED, WHITE, WHITE, 0))

    def test_sizes_that_do_not_divide_evenly(self):
        for size in ((1, 1), (1200, 3), (3, 1200), (247, 350)):
            for which in cards.FRAMES:
                cards.make(which, photo(*size))

    def test_what_is_not_a_photo(self):
        for size, data in (((2, 2), b"\xff" * 15), ((0, 0), b""), ((9999, 1), b"\xff" * 39996), ((True, 1), b"\xff" * 4), ((1, 1), b"\xff\xff\xff\0")):
            with self.assertRaises(ImageError):
                cards.photo(*size, data)


class CardFileTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.mod, self.original = Path(folder.name) / "mod", Path(folder.name) / "original"
        for root in (self.mod, self.original):
            (root / "fe").mkdir(parents=True)
        self.made = {name: cards.make(name, photo(20, 30)) for name in cards.FRAMES}

    @staticmethod
    def put(root, path, data):
        path = root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def write(self, number):
        found = GameFiles(self.mod, self.original).write_card(number, self.made)
        return [(Path(path).relative_to(self.mod).as_posix(), replaced) for path, replaced in found]

    def test_both_files_are_made_from_the_originals_then_replaced(self):
        for folder in (LARGE, SMALL):
            self.put(self.original, f"{folder}/p4001_8000/p5820.big", big())
        paths = [f"{folder}/p4001_8000/p5820.big" for folder in (LARGE, SMALL)]
        self.assertEqual(self.write(5820), [(path, False) for path in paths])
        for path, made in zip(paths, self.made.values()):
            data = (self.mod / path).read_bytes()
            picture = menuart.picture(data)
            self.assertEqual((picture.kind, picture.width, picture.pixels), ("DXT5", made.width, made.pixels))
            files = {name: data[start:start + size] for name, (start, size) in archives.listing(data).items()}
            self.assertEqual((files["0"], files["1"], files["sg2"]), (b"Apt Data", b"Apt constant", b""))
            self.assertEqual((self.original / path).read_bytes(), big())
        self.assertEqual(self.write(5820), [(path, True) for path in paths])
        self.assertTrue((self.mod / f"{paths[0]}.bak").is_file())

    def test_a_new_card_starts_from_another(self):
        for folder in (LARGE, SMALL):
            self.put(self.original, f"{folder}/p0_4000/p1.big", big("2"))
        self.assertEqual([path for path, _ in self.write(4000)], [f"{folder}/p0_4000/p4000.big" for folder in (LARGE, SMALL)])
        self.assertEqual([path for path, _ in self.write(12814)], [f"{folder}/p8001_12000/p12814.big" for folder in (LARGE, SMALL)])
        self.assertEqual(GameFiles(self.mod, self.original).free_card([2, 3]), 4)

    def test_where_cards_cannot_go(self):
        with self.assertRaisesRegex(FolderError, "no PS3 player cards"):
            self.write(7)
        self.put(self.mod, f"{LARGE}/p0_4000/p7.big", big())
        with self.assertRaisesRegex(FolderError, "no PS3 player cards"):
            self.write(7)  # the small one has nothing to start from, so neither is written
        self.assertEqual((self.mod / f"{LARGE}/p0_4000/p7.big").read_bytes(), big())
        xbox = bigf({"2": b"XPR2" + bytes(200)})
        for folder in (LARGE, SMALL):
            self.put(self.original, f"{folder}/p0_4000/p7.big", xbox)
            self.put(self.mod, f"{folder}/p0_4000/p9.big", big())
        self.assertEqual([replaced for _, replaced in self.write(7)], [True, False])
        self.put(self.mod, f"{LARGE}/p0_4000/p8.big", xbox)
        with self.assertRaisesRegex(ImageError, "Xbox"):
            self.write(8)
        with self.assertRaisesRegex(FolderError, "mod files first"):
            GameFiles(None, self.original).write_card(7, self.made)


if __name__ == "__main__":
    unittest.main()
