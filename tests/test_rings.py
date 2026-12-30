import json
import struct
import tempfile
import unittest
from pathlib import Path

from editor import images, masks, rings, rpsgl
from editor.gamefiles import FolderError, GameFiles
from editor.player_form import EditError
from editor.roster import Roster
from tests.make_roster import write_roster

RED, BLUE = (0, 0, 255, 255), (255, 0, 0, 255)  # as the game stores them, blue first


def sheet(*colors):
    """An uncompressed picture with all frames, in these colors by turns."""
    frame = rings.WIDTH * rings.HEIGHT
    pixels = b"".join(bytes(colors[i % len(colors)]) * frame for i in range(rings.FRAMES))
    return images.Texture("BGRA", rings.WIDTH, rings.SHEET, pixels)


class RingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dds = masks.to_dds(sheet(RED, BLUE))
        cls.picture = rings.from_dds(cls.dds)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for part in ("mod", "original"):
            (self.folder / part / "fe").mkdir(parents=True)
        self.roster = Roster(write_roster(self.folder / "roster.db"))
        self.designs = rings.Designs(self.folder / "designs")

    def game(self, mod="mod"):
        return GameFiles(mod and self.folder / mod, self.folder / "original")

    def test_fonts(self):
        folder = self.folder / "ring fonts"
        self.assertEqual(rings.fonts(folder), [])  # no folder
        folder.mkdir()
        name = "Ring Heavy".encode("utf-16-be")
        table = struct.pack(">3H6H", 0, 1, 18, 3, 1, 0x409, 4, len(name), 0) + name
        named = struct.pack(">I4H", 0x10000, 1, 0, 0, 0) + struct.pack(">4sIII", b"name", 0, 28, len(table)) + table
        for file, data in (("b.ttf", named), ("a.OTF", b""), ("c.ttf", named[:40]), ("notes.txt", b"")):
            (folder / file).write_bytes(data)
        self.assertEqual([(one["file"], one["name"]) for one in rings.fonts(folder)],
                         [("a.OTF", "a"), ("b.ttf", "Ring Heavy"), ("c.ttf", "c")])
        self.assertEqual(rings.font("b.ttf", folder), (named, "font/ttf"))
        for wrong in ("notes.txt", "../roster.db", "none.ttf"):
            self.assertIsNone(rings.font(wrong, folder))

    def page(self):
        return rings.page(self.roster, self.game(), 7, self.designs.read)

    def test_files(self):
        self.assertEqual(rings.frame_colors(self.picture)[:3], [(255, 0, 0), (0, 0, 255), (255, 0, 0)])
        made = rings.ring_file(140, 3, self.picture)
        (texture,) = rpsgl.textures(made)
        self.assertEqual((texture.name, texture.kind, texture.width, texture.height, texture.copies, len(made)),
                         ("powerring_140_3", "DXT1", 256, 1024, 11, 175432))
        self.assertEqual(made[0x170:0x174], b"\0\0\0\x08")  # other textures have another setting there
        light = rings.light_file(140, 3, rings.frame_colors(self.picture))
        (texture,) = rpsgl.textures(light)
        self.assertEqual((texture.name, texture.width, texture.height, texture.copies, len(light)),
                         ("powerring_lighting_140_3", 32, 32, 1, 4736))
        self.assertEqual(light[-4096:-3968], b"\xff\xff\0\0" * 32)

    def test_bytes_from_the_window(self):
        packed = b"".join(level.pixels for level in (self.picture, *self.picture.copies))
        self.assertEqual(rings.ring_file(1, 0, rings.texture(packed)), rings.ring_file(1, 0, self.picture))
        with self.assertRaises(ValueError):
            rings.texture(packed[:-1])

    def test_save(self):
        number = self.page()["number"]
        self.assertEqual({ring["from"] for ring in self.page()["rings"]}, {None})
        self.assertIsNone(rings.png(self.game(), number, 1))
        files = rings.save(self.game(), number, {1: self.picture})
        self.assertEqual(files, [f"powerring_{number}_1.rpsgl", f"powerring_lighting_{number}_1.rpsgl"])
        folder = self.folder / "mod/rendering/effects"
        first = (folder / files[0]).read_bytes()
        rings.save(self.game(), number, {1: rings.from_dds(masks.to_dds(sheet(BLUE)))})
        self.assertEqual((folder / f"{files[0]}.bak").read_bytes(), first)
        self.assertNotEqual((folder / files[0]).read_bytes(), first)
        self.assertEqual([ring["from"] for ring in self.page()["rings"]], [None, "mod", *[None] * 5])
        self.assertTrue(rings.png(self.game(), number, 1).startswith(b"\x89PNG"))
        self.assertEqual(rings.export(self.game(), number, 1)[0], f"powerring_{number}_1.dds")
        with self.assertRaises(EditError):
            rings.export(self.game(), number, 2)

    def test_nothing_is_written_when_refused(self):
        for number, pictures in ((1024, {0: self.picture}), (1, {7: self.picture}), (1, {})):
            with self.assertRaises(ValueError):
                rings.save(self.game(), number, pictures)
        with self.assertRaises(FolderError):
            rings.save(self.game(mod=None), 1, {0: self.picture})
        for data, why in ((b"PNG", "isn't a DDS"), (masks.to_dds(images.Texture("BGRA", 256, 32, bytes(256 * 32 * 4))), "256 × 32")):
            with self.assertRaisesRegex(images.ImageError, why):
                rings.from_dds(data)
        self.assertFalse((self.folder / "mod/rendering").exists())

    def test_a_number_no_arena_or_file_has(self):
        self.assertEqual(self.page()["free"], 11)  # the art ID of the Oilers
        rings.save(self.game(), 11, {6: self.picture})
        self.assertEqual(self.page()["free"], rings.FIRST_FREE)
        rings.save(self.game(), rings.FIRST_FREE, {6: self.picture})
        self.assertEqual(self.page()["free"], rings.FIRST_FREE + 1)
        self.roster.arena_data.edit(7, {"ring": rings.FIRST_FREE + 1})
        self.assertEqual((self.page()["number"], self.page()["free"]), (rings.FIRST_FREE + 1, rings.FIRST_FREE + 2))
        self.assertIn("Edmonton Oilers", [team["name"] for team in self.page()["teams"]])
        with self.assertRaises(LookupError):
            rings.page(self.roster, self.game(), 99, self.designs.read)

    def test_designs(self):
        self.assertIsNone(self.designs.read(5))
        self.designs.write(5, {"word": "WHALERS", "logo": "QUJD"})
        self.assertEqual(self.designs.read(5)["word"], "WHALERS")
        for wrong in ([], {"logo": "<x>"}, {"word": "x" * rings.LARGEST_DESIGN}):
            with self.assertRaises(ValueError):
                self.designs.write(5, wrong)
        (self.folder / "designs/6.json").write_text(json.dumps([1]))
        self.assertIsNone(self.designs.read(6))
