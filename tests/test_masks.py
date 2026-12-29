import hashlib
import struct
import tempfile
import unittest
from pathlib import Path

from editor import images, masks
from editor.gamefiles import FolderError, GameFiles
from editor.roster import Roster
from tests.make_roster import write_roster

PATH = "rendering/goaliehelmet/goaliehelmet_{}_{}_cm.rpsgl"


def dds(color=0xF800, side=512, kind=b"DXT1", copies=10, dx10=None):
    """A .dds in one color, as Photoshop would save it."""
    head = b"DDS " + struct.pack("<7I", 124, 0xA1007, side, side, 0, 0, copies) + bytes(44)
    head += struct.pack("<II4s5I", 32, 4, b"DX10" if dx10 else kind, 0, 0, 0, 0, 0) + bytes(20)
    head += struct.pack("<5I", dx10, 3, 0, 1, 0) if dx10 else b""
    block = bytes(images.BLOCKS[kind.decode()] - 8) + struct.pack("<HHI", color, 0, 0)
    return head + b"".join(block * max(1, (side >> i) // 4) ** 2 for i in range(copies))


class MaskTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.mod, self.original = Path(folder.name) / "mod", Path(folder.name) / "original"
        for root in (self.mod, self.original):
            (root / "fe").mkdir(parents=True)

    @staticmethod
    def put(root, style, paint, data, ending=".rpsgl"):
        path = (root / PATH.format(style, paint)).with_suffix(ending)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def game(self):
        return GameFiles(self.mod, self.original)

    def test_headers_are_the_games_own(self):
        # From goaliehelmet_0_0, 0_11 and 0_100 of the original game.
        for name, expected in HEADERS.items():
            self.assertEqual(hashlib.sha1(masks.header(name)).hexdigest(), expected)

    def test_there_and_back(self):
        made = masks.from_dds(dds(), "goaliehelmet_0_7_cm")
        self.assertEqual(len(made), 175416)
        picture = images.read(made)
        self.assertEqual((picture.kind, picture.width, len(picture.copies)), ("DXT1", 512, 9))
        self.assertEqual(masks.from_dds(masks.to_dds(picture), "goaliehelmet_0_7_cm"), made)

    def test_other_ways_to_save_the_same(self):
        made = masks.from_dds(dds(), "a")
        self.assertEqual(masks.from_dds(dds(dx10=71), "a"), made)
        self.assertEqual(masks.from_dds(dds(copies=8), "a"), made)  # down to 4 by 4

    def test_other_formats_become_dxt1(self):
        for kind in (b"DXT3", b"DXT5"):
            self.assertEqual(masks.from_dds(dds(kind=kind), "a"), masks.from_dds(dds(), "a"))
        plain = masks.to_dds(images.plain(images.read(dds(0xFFFF))))
        self.assertEqual(images.rows(images.read(masks.from_dds(plain, "a"))), images.rows(images.read(dds(0xFFFF))))

    def test_what_the_game_cannot_use(self):
        for data, why in ((dds(side=1024, copies=11), "1024 × 1024"),
                          (dds(copies=1), "no mipmaps"), (dds(copies=4), "only some"), (dds()[:5000], "damaged"),
                          (dds(dx10=98), "format"), (b"8BPS", "isn't a DDS"), (b"DDS ", "damaged")):
            with self.assertRaisesRegex(images.ImageError, why):
                masks.from_dds(data, "a")

    def test_a_mask_only_in_the_original_becomes_one_in_the_mod(self):
        original = self.put(self.original, 0, 7, masks.from_dds(dds(), "goaliehelmet_0_7_cm"))
        before = original.read_bytes()
        path, replaced = self.game().write_mask(0, 7, dds(0x001F))
        self.assertEqual((Path(path), replaced), (self.mod / PATH.format(0, 7), False))
        self.assertEqual(original.read_bytes(), before)
        self.assertEqual([p.name for p in Path(path).parent.iterdir()], ["goaliehelmet_0_7_cm.rpsgl"])
        self.assertEqual(self.game().layers("mask", 7, 0)[0].pixels[:2], b"\x1f\x00")

    def test_the_mods_mask_is_replaced_and_the_first_one_kept(self):
        first = masks.from_dds(dds(), "goaliehelmet_0_7_cm")
        path = self.put(self.mod, 0, 7, first)
        for color in (0x001F, 0x07E0):
            self.assertEqual(self.game().write_mask(0, 7, dds(color)), (str(path), True))
        self.assertEqual(path.with_name(path.name + ".bak").read_bytes(), first)
        self.assertEqual(images.read(path.read_bytes()).pixels[:2], b"\xe0\x07")
        self.assertEqual(self.game().available()["mask"], ["0_7", "8_7"])

    def test_a_bad_picture_changes_nothing(self):
        path = self.put(self.mod, 0, 7, b"mine")
        with self.assertRaises(images.ImageError):
            self.game().write_mask(0, 7, dds(copies=1))
        self.assertEqual([p.read_bytes() for p in path.parent.iterdir()], [b"mine"])

    def test_where_masks_cannot_go(self):
        with self.assertRaisesRegex(FolderError, "mod files first"):
            GameFiles(None, self.original).write_mask(0, 7, dds())
        with self.assertRaisesRegex(FolderError, "no paint"):
            self.game().write_mask(8, 7, dds())
        self.put(self.original, 0, 7, b"", ".rx2")
        with self.assertRaisesRegex(FolderError, "Xbox"):
            self.game().write_mask(0, 7, dds())
        self.put(self.mod, 0, 6, b"")
        self.game().write_mask(0, 7, dds())

    def test_paints_are_named(self):
        roster = Roster(str(write_roster(self.mod / "Roster.db")))
        def names(style):
            return {o["value"]: o["label"] for o in roster.schema(self.game())["maskPaints"].get(style, [])}
        # Without game files there is still what the teams and goalies wear.
        self.assertEqual(names(0)[11], "Edmonton Oilers / Oulun Kärpät (#11)")
        for style, paint in ((0, 9), (0, 11), (0, 137), (0, 50), (1, 0), (7, 260)):
            self.put(self.original, style, paint, b"")
        for paint in (11, 300):
            self.put(self.mod, 0, paint, b"")
        self.assertEqual(list(names(0).items()), [
            (11, "Edmonton Oilers / Oulun Kärpät (#11)"), (137, "Edmonton Oilers backup (#137)"),
            (300, "Added by your mod #300"), (9, "Create-a-player #9 (Dominik Hasek)"), (50, "Create-a-player #50")])
        self.assertEqual(names(1), {0: "Create-a-player #0"})  # every team has it
        self.assertEqual(names(7), {260: "Create-a-player #260"})
        self.assertEqual(names(8)[11], names(0)[11])
        self.assertEqual(roster.schema()["goalie"]["fields"]["maskStyle"]["options"][6], {"value": 6, "label": "Bird cage"})


HEADERS = {
    "goaliehelmet_0_0_cm": "6a624f09f38b31387b549283454fd1dff8cd3628",
    "goaliehelmet_0_11_cm": "aaa740b7c552da1bf24a79c15281d04427efda9f",
    "goaliehelmet_0_100_cm": "a979f671682174d0b5e28947bbeb44032490819b",
}
