import struct
import tempfile
import unittest
from pathlib import Path

from editor import arenas, images, masks, rpsgl
from editor.gamefiles import FolderError, GameFiles
from editor.player_form import EditError
from editor.roster import Roster
from tests.make_roster import write_roster
from tests.test_masks import dds

SHAPES = b"\x07" * 100  # stands in for a 3D model's


def building(*pictures):
    """A file like a building's: for each .dds a texture and a material that uses it, and shapes after the pixels.
    pictures: (.dds, the material's name, the setting)."""
    head, table, pixels = bytearray(0x200), [], b""

    def add(kind, data):
        table.append((len(head), 0, len(data), 4, 0, kind))
        head.extend(data + bytes(-len(data) % 16))

    def add_pixels(data):
        nonlocal pixels
        pixels += bytes(-len(pixels) % 128)
        table.append((len(pixels), 0, len(data), 128, 1, rpsgl.PIXELS))
        pixels += data

    names = []
    for picture, material, setting in pictures:
        new = images.read(picture)
        add_pixels(b"".join(level.pixels for level in (new, *new.copies)))
        about = bytearray(0x38)
        code = rpsgl.CODES[new.kind]
        struct.pack_into(">I", about, 0, len(table) - 1)
        struct.pack_into(">III", about, 0x1C, 0xDE1, code, code)
        struct.pack_into(">HHB", about, 0x30, new.width, new.height, 1 + len(new.copies))
        add(rpsgl.TEXTURE, bytes(about))
        texture, at = len(table) - 1, len(head)
        texts = at + 20 + 12
        about = struct.pack("<IIII", 2, 0, 1, 0) + bytes(4) + struct.pack(
            "<3I", texts, texts + len(setting) + 1, texts + len(setting) + 2)
        add(rpsgl.SETTINGS, about + setting.encode() + b"\0\0sampler2D\0")
        at = len(head)
        add(rpsgl.MATERIAL, struct.pack(">6I", 1, len(table) - 1, 0, 0, at + 20, texture))
        names.append((material, len(table)))
        add(0xEF0005, b"about the material")
    add_pixels(SHAPES)
    at = len(head)
    listed, texts = b"", b""
    for name, index in names:
        listed += struct.pack(">III", at + 8 + 12 * len(names) + len(texts), 0xEF0005, index)
        texts += name.encode() + b"\0"
    add(rpsgl.NAMES, struct.pack(">HHI", 0x100, len(names), 0x1505) + listed + texts)
    struct.pack_into(">I", head, 0x20, len(table))
    struct.pack_into(">I", head, 0x30, len(head))
    head[:12] = b"\x89RW4ps3\0\r\n\x1a\n"
    for part in table:
        head.extend(struct.pack(">6I", *part))
    head.extend(bytes(-len(head) % 128))
    struct.pack_into(">III", head, 0x44, len(head), 128, len(pixels))
    return bytes(head) + pixels


def pixels(data, index):
    return rpsgl.picture(data, index).pixels


RED, BLUE, GREEN = dds(side=64, copies=7), dds(0x1F, side=32, copies=6), dds(0x7E0, side=128, copies=8)
FILE = building((RED, "cloth_bos_ban1_Clone_12", "diffuseTexture"), (BLUE, "PlasticAmbient_x", "ambientTexture"))


class RpsglTest(unittest.TestCase):
    def test_lists_textures_and_their_uses(self):
        first, second = rpsgl.textures(FILE)
        self.assertEqual((first.kind, first.width, first.copies, first.uses), ("DXT1", 64, 7, {("cloth_bos_ban1", "diffuseTexture")}))
        self.assertEqual((second.width, second.uses), (32, {("PlasticAmbient_x", "ambientTexture")}))

    def test_the_same_picture_changes_nothing(self):
        self.assertEqual(rpsgl.replace(FILE, 1, images.read(RED)), FILE)

    def test_another_size_moves_what_follows(self):
        for new in (GREEN, dds(0x7E0, side=16, copies=5), dds(0x7E0, side=128, copies=8, kind=b"DXT5")):
            made = rpsgl.replace(FILE, 1, images.read(new))
            self.assertEqual(pixels(made, 1), images.read(new).pixels)
            second = rpsgl.textures(made)[1].index
            self.assertEqual(pixels(made, second), images.read(BLUE).pixels)
            self.assertTrue(made.endswith(SHAPES))
            base, _, total = struct.unpack_from(">III", made, 0x44)
            self.assertEqual(base + total, len(made))
            for part in rpsgl._parts(made):
                if part.kind == rpsgl.PIXELS:
                    self.assertEqual(part.start % 128, 0)
            self.assertEqual(rpsgl.replace(made, 1, images.read(RED)), FILE)

    def test_fewer_mipmaps(self):
        only = building((dds(side=64, copies=1), "a", "diffuseTexture"))
        self.assertEqual(rpsgl.replace(only, 1, images.read(RED)), only)
        self.assertEqual(rpsgl.replace(FILE, 1, images.read(dds(side=64, copies=5))), FILE)  # down to 4 by 4
        for copies, why in ((1, "no mipmaps"), (3, "only some")):
            with self.assertRaisesRegex(images.ImageError, why):
                rpsgl.replace(FILE, 1, images.read(dds(side=64, copies=copies)))

    def test_a_new_file(self):
        made = rpsgl.single("centerlogo_12_cm", images.read(GREEN))
        self.assertEqual([t.name for t in rpsgl.textures(made)], ["centerlogo_12_cm"])
        self.assertEqual(rpsgl.replace(made, 1, images.read(GREEN)), made)

    def test_refuses_what_it_cannot_use(self):
        for data in (b"", b"BIGF" + bytes(200), FILE[:0x60], FILE[:0x30] + b"\xff" * 4 + FILE[0x34:]):
            with self.assertRaises(images.ImageError):
                rpsgl.textures(data)
        odd = images.Texture("DXT1", 48, 64, bytes(48 * 32))
        with self.assertRaisesRegex(images.ImageError, "48 × 64"):
            rpsgl.replace(FILE, 1, odd)
        with self.assertRaises(images.ImageError):
            rpsgl.replace(FILE, 0, images.read(RED))


class ArenaTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.mod, self.original = Path(folder.name) / "mod", Path(folder.name) / "original"
        for root in (self.mod, self.original):
            (root / "fe").mkdir(parents=True)
        self.roster = Roster(write_roster(Path(folder.name) / "roster.db"))
        self.building = self.put(self.original, "building", 3, FILE)

    @staticmethod
    def put(root, kind, number, data):
        path = root / (arenas.FILES[kind][0].format(number) + ".rpsgl")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def game(self):
        return GameFiles(self.mod, self.original)

    def files(self):
        return {(file["kind"], file["number"]): file for file in arenas.page(self.roster, self.game(), 7)["files"]}

    def test_page(self):
        found = self.files()
        self.assertEqual([t["label"] for t in found["building", 3]["textures"]], ["Banners", "Light and shadow"])
        self.assertEqual(found["building", 3]["from"], "original")
        self.assertEqual(found["center", 11]["teams"], ["Edmonton Oilers"])
        self.assertEqual(found["center", 0]["teams"], ["SKA"])  # another home team, with its own art
        self.assertEqual(found["line", 11]["from"], None)
        self.assertEqual(found["center", 0]["others"], ["Oulun Kärpät", "Acadie-Bathurst Titan"])
        with self.assertRaises(LookupError):
            arenas.page(self.roster, self.game(), 99)

    def test_import_creates_then_replaces(self):
        path, replaced, note = arenas.put(self.game(), "building", 3, 1, GREEN)
        self.assertEqual((Path(path).parent, replaced, note), (self.mod / "rendering/stadium", False, None))
        self.assertEqual(self.building.read_bytes(), FILE)
        first = Path(path).read_bytes()
        self.assertTrue(arenas.put(self.game(), "building", 3, 6, GREEN)[1])
        self.assertEqual(Path(path + ".bak").read_bytes(), first)
        made = Path(path).read_bytes()
        self.assertEqual({pixels(made, i) for i in (1, 6)}, {images.read(GREEN).pixels})
        self.assertEqual(self.files()["building", 3]["from"], "mod")
        self.assertTrue(arenas.png(self.game(), "building", 3, 1).startswith(b"\x89PNG"))

    def test_a_file_neither_game_has(self):
        path, replaced, _ = arenas.put(self.game(), "center", 11, None, GREEN)
        self.assertEqual((Path(path).name, replaced), ("centerlogo_11_cm.rpsgl", False))
        with self.assertRaises(EditError):
            arenas.put(self.game(), "center", 11, None, GREEN)

    def test_nothing_is_written_when_refused(self):
        for index, data in ((1, b"PNG"), (1, dds(side=64, copies=1)), (0, GREEN), (99, GREEN)):
            with self.assertRaises((images.ImageError, EditError)):
                arenas.put(self.game(), "building", 3, index, data)
        with self.assertRaises(FolderError):
            arenas.put(GameFiles(None, self.original), "building", 3, 1, GREEN)
        self.assertFalse((self.mod / "rendering").exists())

    def test_other_formats_become_the_one_of_the_destination(self):
        for new in (dds(0x7E0, side=64, copies=7, kind=b"DXT5"), masks.to_dds(images.plain(images.read(dds(0x7E0, side=64, copies=7))))):
            path, _, note = arenas.put(self.game(), "building", 3, 1, new)
            texture = rpsgl.textures(Path(path).read_bytes())[0]
            self.assertEqual((texture.kind, texture.copies), ("DXT1", 7))
            self.assertIn("to DXT1", note)
        self.put(self.original, "center", 5, rpsgl.single("centerlogo_5_cm", images.read(dds(side=64, copies=7, kind=b"DXT5"))))
        path = arenas.put(self.game(), "center", 11, None, GREEN)[0]
        self.assertEqual(rpsgl.textures(Path(path).read_bytes())[0].kind, "DXT5")

    def test_notes(self):
        self.put(self.mod, "building", 3, building((dds(side=64, copies=7, kind=b"DXT5"), "a", "diffuseTexture")))
        self.assertIn("see-through", arenas.put(self.game(), "building", 3, 1, GREEN)[2])

    def test_export(self):
        name, texture = arenas.export(self.game(), "building", 3, 1)
        self.assertEqual(name, "stadium_3_1_cloth_bos_ban1.dds")
        self.assertEqual(rpsgl.replace(FILE, 1, images.read(masks.to_dds(texture))), FILE)
        for number, index in ((3, 0), (4, 1)):
            with self.assertRaises(EditError):
                arenas.export(self.game(), "building", number, index)
