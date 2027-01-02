import struct
import tempfile
import unittest
from pathlib import Path

from editor import containers, images, masks, rpsgl
from editor.gamefiles import GameFiles
from editor.images import ImageError
from editor.player_form import EditError
from tests.test_arenas import BLUE, FILE, GREEN, RED
from tests.test_masks import dds


def plain(width, height, color=b"\x10\x20\x30\xff"):
    return masks.to_dds(images.Texture("BGRA", width, height, color * (width * height)))


def archive(*files):
    """A .big of the menus. files: (name, what is in it)."""
    names = [name.encode() + b"\0" for name, _ in files]
    start = 16 + sum(8 + len(name) for name in names) + 8
    start += -start % 64
    listed, body = b"", b""
    for name, (_, data) in zip(names, files):
        listed += struct.pack(">II", start + len(body), len(data)) + name
        body += data + bytes(-len(data) % 64)
    head = b"BIGF" + struct.pack("<I", start + len(body)) + struct.pack(">II", len(files), 16 + len(listed)) + listed
    return head.ljust(start, b"\0") + body


SCREEN = archive(("0.apt", b"Apt Data and more"), ("pics/one.dds", dds(side=64)[:128 + 2048]), ("none", b""),
                 ("two.dds", plain(8, 4)), ("geo.rpsgl", FILE))


class ContainersTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.write("original/rendering/referee/shirt_0_cm.rpsgl", FILE)
        self.write("original/rendering/ice/old.rx2", b"?")
        self.write("original/fe/ion/game/screen.big", SCREEN)
        self.write("original/scenario/scenario_1.big", b"?")
        self.write("original/audio/horn.abk", b"?")
        self.write("original/cache.big", b"?")
        self.write("mod/rendering/referee/shirt_1_cm.rpsgl", FILE)
        self.write("mod/rendering/referee/shirt_1_cm.rpsgl.bak", FILE)

    def write(self, path, data):
        path = self.folder / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def game(self):
        return GameFiles(str(self.folder / "mod"), str(self.folder / "original"))

    def put(self, path, item, picture):
        return containers.put(self.game(), path, item, picture)

    def test_lists_what_can_have_textures(self):
        self.write("mod/rendering/ice/old.rx2", b"?")
        self.assertEqual(containers.index(self.game()), [
            ["fe/ion/game", [["screen.big", 2]]],
            ["rendering/ice", [["old.rx2", 3]]],
            ["rendering/referee", [["shirt_0_cm.rpsgl", 2], ["shirt_1_cm.rpsgl", 1]]]])

    def test_every_texture_of_a_file(self):
        game = self.game()
        page = containers.page(game, "rendering/referee/shirt_0_cm.rpsgl")
        self.assertEqual((page["from"], page["inMod"], page["ps3"]), ("original", False, True))
        self.assertEqual([(t["item"], t["width"], t["materials"]) for t in page["textures"]],
                         [("1", 64, ["cloth_bos_ban1"]), (str(rpsgl.textures(FILE)[1].index), 32, ["PlasticAmbient_x"])])
        page = containers.page(game, "fe/ion/game/screen.big")
        self.assertEqual([(t["item"], t["name"], t["kind"], t["width"]) for t in page["textures"]],
                         [("1", "one", "DXT1", 64), ("3", "two", "BGRA", 8), ("4.1", "", "DXT1", 64),
                          (f"4.{rpsgl.textures(FILE)[1].index}", "", "DXT1", 32)])
        for t in page["textures"]:
            self.assertEqual(containers.png(game, page["path"], t["item"], widest=32)[:4], b"\x89PNG")
            data, name = containers.export(game, page["path"], t["item"])
            self.assertEqual((images.read(data).width, name[-4:]), (t["width"], ".dds"))
        self.assertIsNone(containers.png(game, page["path"], "0"))
        self.assertTrue(containers.page(game, "rendering/ice/old.rx2")["textures"] == [])

    def test_only_files_inside_the_game(self):
        self.write("secret/x.rpsgl", FILE)
        for path in ("../secret/x.rpsgl", "rendering/../../secret/x.rpsgl", str(self.folder / "secret/x.rpsgl"), "C:/x/y.rpsgl",
                     "rendering\\..\\x/y.rpsgl", "x.rpsgl", "audio/horn.abk", "rendering/.. /x.rpsgl", ""):
            with self.assertRaises(LookupError):
                containers.page(self.game(), path)
            with self.assertRaises(LookupError):
                self.put(path, "1", RED)
        with self.assertRaises(EditError):
            containers.page(self.game(), "rendering/referee/shirt_9_cm.rpsgl")

    def test_import_copies_the_originals_file(self):
        path = "rendering/referee/shirt_0_cm.rpsgl"
        target, replaced, note = self.put(path, "1", dds(0x7E0, side=128, copies=8, kind=b"DXT5"))
        self.assertEqual((Path(target), replaced), (self.folder / "mod" / path, False))
        self.assertIn("Converted", note)
        made = Path(target).read_bytes()
        self.assertEqual(rpsgl.picture(made, 1).pixels, images.read(GREEN).pixels)
        self.assertEqual((self.folder / "original" / path).read_bytes(), FILE)
        game = self.game()
        self.assertEqual(containers.page(game, path)["textures"][0]["width"], 128)
        old = containers.page(game, path, "original")
        self.assertEqual((old["from"], old["inMod"], old["textures"][0]["width"]), ("original", True, 64))
        self.assertTrue(self.put(path, "1", RED)[1])
        self.assertEqual(Path(f"{target}.bak").read_bytes(), made)

    def test_import_into_a_menu_file(self):
        path = "fe/ion/game/screen.big"
        target, _, _ = self.put(path, "3", plain(8, 4, b"\1\2\3\4"))
        target = Path(target)
        self.assertEqual(target, self.folder / "mod" / path)
        before, after = (containers.menuart.files(data) for data in (SCREEN, target.read_bytes()))
        self.assertEqual([a == b for a, b in zip(before, after)], [True, True, True, False, True])
        self.put(path, "4.1", GREEN)  # a whole .rpsgl file in it, whose textures can change size
        self.put(path, "1", dds(0x1F, side=64, copies=7, kind=b"DXT5"))
        page = containers.page(self.game(), path)
        self.assertEqual([(t["kind"], t["width"]) for t in page["textures"]], [("DXT1", 64), ("BGRA", 8), ("DXT1", 128), ("DXT1", 32)])
        after = containers.menuart.files(target.read_bytes())
        self.assertEqual(len(after[1][0]), 128 + 2048)
        self.assertEqual((after[0], after[2]), (before[0], before[2]))
        with self.assertRaisesRegex(ImageError, "64 × 64"):
            self.put(path, "1", dds(side=32, copies=6))

    def test_the_same_picture_keeps_a_menu_file(self):
        path = "fe/ion/game/screen.big"
        for item in ("1", "3", "4.1"):
            self.put(path, item, containers.export(self.game(), path, item)[0])
        self.assertEqual((self.folder / "mod" / path).read_bytes(), SCREEN)

    def test_refuses_what_it_cant_use(self):
        path = "rendering/referee/shirt_0_cm.rpsgl"
        for picture in (b"PNG", b"DDS nothing", dds(side=64, copies=1)):
            with self.assertRaises(ImageError):
                self.put(path, "1", picture)
        for item in ("0", "99", "x", "1.1"):
            with self.assertRaises(EditError):
                self.put(path, item, RED)
        self.write("original/rendering/referee/bad_cm.rpsgl", FILE[:0x210])
        self.assertTrue(containers.page(self.game(), "rendering/referee/bad_cm.rpsgl")["damaged"])
        with self.assertRaises((ImageError, EditError)):
            self.put("rendering/referee/bad_cm.rpsgl", "1", RED)
        self.assertEqual([p.name for p in (self.folder / "mod/rendering/referee").iterdir()].count("shirt_0_cm.rpsgl"), 0)


if __name__ == "__main__":
    unittest.main()
