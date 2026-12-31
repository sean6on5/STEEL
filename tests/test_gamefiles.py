import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from editor import images
from editor.dbfile import crc
from editor.loc import key_hash
from editor.gamefiles import CARDS, FolderError, GameFiles, game_root
from tests.test_archives import bigf, eb

RED, BLUE = 0xF800, 0x001F


def dds(width, height, pixels):
    """An uncompressed picture. pixels: (red, green, blue, alpha) each."""
    body = b"".join(bytes((b, g, r, a)) for r, g, b, a in pixels)
    head = b"DDS " + struct.pack("<7I", 124, 0x1007, height, width, 0, 0, 0) + bytes(44)
    return head + struct.pack("<II4s5I", 32, 0x41, b"", 32, 0xFF0000, 0xFF00, 0xFF, 0xFF000000) + bytes(20) + body


def card(color):
    clear = (0, 0, 0, 0)
    return bigf({"P.apt": b"nothing", "tex": dds(4, 4, [clear] * 5 + [color] * 2 + [clear] * 9)})


def rpsgl(textures):
    """textures: {name: (size, color as the game stores it)}, as DXT1."""
    names = b"".join(name.encode() + b".Raster\0" for name in textures)
    records, body = 0x100, b""
    descriptions = records + 0x30 * len(textures) + 0x20
    start = descriptions + 0x40 * len(textures) + len(names)
    out = bytearray(start)
    out[:4] = b"\x89RW4"
    struct.pack_into(">I", out, 0x44, start)
    out[start - len(names):] = names
    for i, (size, color) in enumerate(textures.values()):
        pixels = struct.pack("<HHI", color, 0, 0) * (size // 4) ** 2
        at, about = records + 0x20 + i * 0x30, descriptions + i * 0x40
        struct.pack_into(">III", out, at - 0x14, len(body), 128, len(pixels))
        struct.pack_into(">II", out, at, 0x00010030, about)
        struct.pack_into(">H", out, about + 0x18 + 0x0A, 0x83F1)
        struct.pack_into(">HHB", out, about + 0x18 + 0x18, size, size, 1)
        body += pixels
    return bytes(out) + body


def language(texts):
    """A language database with its texts packed the way the game does."""
    letters = sorted({byte for pair in texts.items() for text in pair for byte in text.encode()})
    codes, nodes = {}, []

    def branch(some, bits):
        mine = len(nodes)
        nodes.append([0] * 4)
        for side, half in enumerate((some[:len(some) // 2], some[len(some) // 2:])):
            if len(half) > 1:
                nodes[mine][side * 2] = branch(half, bits + str(side))
            else:
                nodes[mine][side * 2 + 1] = half[0]
                codes[half[0]] = bits + str(side)
        return mine
    branch(letters, "")
    heap = bytearray(byte for node in nodes for byte in node)

    def add(text, prefix):
        at = len(heap)
        bits = "".join(codes[byte] for byte in text.encode())
        bits += "0" * (-len(bits) % 8)
        heap.extend(len(text.encode()).to_bytes(prefix, "big"))
        heap.extend(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))
        return at
    rows = b"".join(struct.pack(">IIII", add(key, 1), add(text, 2) if text else 0xFFFFFFFF, key_hash(key), 0)
                    for key, text in sorted(texts.items(), key=lambda pair: key_hash(pair[0])))
    table = bytearray(40)
    struct.pack_into(">II", table, 4, 66, 16)
    struct.pack_into(">IHH", table, 16, len(heap), len(texts), len(texts))
    table[28] = 3
    columns = struct.pack(">" + "II4sI" * 3, 13, 0, b"VhAs", 800, 14, 32, b"bYbZ", 32000, 3, 64, b"jKhj", 32)
    body = columns + rows + bytes(heap)
    body += bytes(4 - len(body) % 4)
    names = b"GJCv" + bytes(4)
    head = struct.pack(">2sHIIII", b"DB", 8, 1 << 24, 24 + len(names) + 40 + len(body) + 4, 0, 1)
    struct.pack_into(">I", table, 0, crc(names))
    struct.pack_into(">I", table, 36, crc(table[4:36]))
    return head + struct.pack(">I", crc(head)) + names + bytes(table) + body + struct.pack(">I", crc(body))


def color_of(png):
    """The first pixel."""
    length = struct.unpack_from(">I", png, 33)[0]
    return tuple(zlib.decompress(png[41:41 + length])[1:5])


def size_of(png):
    return struct.unpack_from(">II", png, 16)


class GameFilesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.mod, self.original = Path(folder.name) / "mod", Path(folder.name) / "Export"
        for root in (self.mod, self.original):
            (root / "fe").mkdir(parents=True)

    @staticmethod
    def put(root, path, data):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(data)

    def game(self):
        return GameFiles(self.mod, self.original)

    def test_the_mods_card_wins(self):
        self.put(self.mod, f"{CARDS}/p0_4000/p7.big", card((255, 0, 0, 255)))
        for bucket, number in (("p0_4000", 7), ("p8001_12000", 30005)):
            self.put(self.original, f"{CARDS}/{bucket}/p{number}.big", card((0, 0, 255, 255)))
        game = self.game()
        self.assertEqual(game.available()["card"], [7, 30005])
        self.assertEqual(color_of(game.picture("card", 7)), (255, 0, 0, 255))
        self.assertEqual(color_of(game.picture("card", 30005)), (0, 0, 255, 255))
        self.assertEqual(size_of(game.picture("card", 7)), (2, 1))  # without the empty edges
        self.assertIsNone(game.picture("card", 8))
        self.assertEqual((game.summary("mod")["cards"], game.summary("original")["cards"]), (1, 2))

    def test_a_card_changes_with_its_file(self):
        path = f"{CARDS}/p0_4000/p7.big"
        self.put(self.mod, path, card((255, 0, 0, 255)))
        game = self.game()
        before = game.look("card", 7), game.picture("card", 7)
        self.put(self.mod, path, card((0, 255, 0, 255)) + b" ")
        self.assertNotEqual(game.look("card", 7), before[0])
        self.assertEqual(color_of(game.picture("card", 7)), (0, 255, 0, 255))

    def test_cards_in_an_archive(self):
        (self.original / "cache.big").write_bytes(eb({(f"{CARDS}/p0_4000", "p7.big"): card((255, 0, 0, 255))}))
        self.assertEqual(color_of(self.game().picture("card", 7)), (255, 0, 0, 255))

    def test_heads_and_eyes_are_left_alone(self):
        self.put(self.mod, "rendering/player/texlib_9.rpsgl", rpsgl({"hair_9_cm": (8, BLUE), "head_9_cm": (16, RED)}))
        for kind in ("head", "eyecolor"):
            self.put(self.mod, f"fe/ion/artassets/createplayer/{kind}/{kind}9.big", card((0, 255, 0, 255)))
            self.assertNotIn(kind, self.game().available())
            self.assertIsNone(self.game().picture(kind, 9))

    def test_new_gear_is_drawn_from_its_textures(self):
        menu = "fe/ion/artassets/createplayer/pads/pads{}.big"
        parts = "rendering/goaliepad/goaliepad_{}_0_{}.rpsgl"
        red, blue = rpsgl({"a": (16, RED)}), rpsgl({"a": (16, BLUE)})
        for number in (1, 2):
            self.put(self.original, menu.format(number), card((0, 255, 0, 255)))
            for part in ("dm", "tm"):
                self.put(self.original, parts.format(number, part), red)
                # The mod has the same pads 1, and replaced pads 2 without making a picture of them.
                self.put(self.mod, parts.format(number, part), red if number == 1 else blue)
        self.put(self.mod, parts.format(3, "dm"), red)
        self.put(self.original, menu.format(100), card((0, 255, 0, 255)))
        game = self.game()
        self.assertEqual(game.available()["pads"], [1, 2])  # 3 has no colors, and 100 is only in the menus
        self.assertEqual(color_of(game.picture("pads", 1)), (0, 255, 0, 255))
        self.assertEqual(color_of(game.picture("pads", 2)), (0, 0, 255, 255))

    def test_layers_for_the_3d_models(self):
        path = "rendering/blocker/{}blocker_{}_5_{}.rpsgl"
        for part, color in (("0_dm", RED), ("0_tm", RED), ("1_tm", RED), ("2_tm", RED)):
            for size in ("fe", ""):
                self.put(self.original, path.format(size, 1, part), rpsgl({"a": (32 if size else 16, color)}))
        sizes = lambda: [layer.width for layer in self.game().layers("blocker", 5, 1)]
        self.assertEqual(sizes(), [32] * 4)
        self.assertIsNone(self.game().layers("blocker", 5, 0))
        self.assertIsNone(self.game().layers("skate", 5))
        stick = "rendering/goaliestick/goaliestick_5_{}.rpsgl"
        self.put(self.original, stick.format("dm"), rpsgl({"a": (16, RED)}))
        self.assertIsNone(self.game().layers("stick", 5))
        self.put(self.original, stick.format("tm"), rpsgl({"a": (16, RED)}))
        self.assertEqual(len(self.game().layers("stick", 5)), 2)
        # New gear in the mod with fewer masks doesn't get the last one of what it replaced.
        for part in ("0_dm", "0_tm", "1_tm"):
            self.put(self.mod, path.format("", 1, part), rpsgl({"a": (16, BLUE)}))
        self.assertEqual(sizes(), [16] * 3)
        # One changed mask leaves the others in place.
        for part in ("0_dm", "0_tm"):
            (self.mod / path.format("", 1, part)).unlink()
        self.assertEqual(sizes(), [16] * 4)

    def test_layers_for_skaters(self):
        rendering = "rendering/{}.rpsgl"
        self.assertIsNone(self.game().layers("skates", 7))
        for name in ("skate/texlib_7", "playerstick/texlib_8", "helmet/helmet_0_6_0_dm", "helmet/helmet_0_6_tm",
                     "glove/glove_9_0_dm", "glove/glove_9_0_tm", "glove/glove_9_1_tm"):
            self.put(self.original, rendering.format(name), rpsgl({"a": (16, RED)}))
        game = self.game()
        self.assertEqual([len(game.layers(*gear)) for gear in (("skates", 7), ("playerstick", 8), ("helmet", 6), ("gloves", 9))],
                         [1, 1, 2, 3])

    def test_models_of_parts(self):
        self.put(self.original, "rendering/skate/skatetongue_3_2.rpsgl", b"tongue")
        self.assertEqual(self.game().model("tongue", 3), b"tongue")
        self.assertIsNone(self.game().model("tongue", 1))
        self.assertIsNone(self.game().model("tongue"))
        self.put(self.original, "rendering/helmet/visor_6_1_2.rpsgl", b"visor")
        self.assertEqual(self.game().model("visor", 6, 1), b"visor")
        self.assertIsNone(self.game().model("pads"))
        self.put(self.original, "rendering/jersey/jersey_0_1_2_0_0_2.rpsgl", b"edge")
        self.assertEqual(self.game().model("jersey", 1), b"edge")
        self.assertIsNone(self.game().model("jersey", 0))

    def test_masks(self):
        self.put(self.mod, "rendering/goaliehelmet/goaliehelmet_0_12_cm.rpsgl", rpsgl({"a": (16, RED)}))
        game = self.game()
        self.assertEqual(game.available()["mask"], ["0_12", "8_12"])
        self.assertEqual(len(game.layers("mask", 12, 0)), 1)
        self.assertIsNone(game.layers("mask", 12, 1))
        self.assertTrue(game.picture("mask", (8, 12)))
        self.assertIsNone(game.picture("mask", (1, 12)))

    def test_damaged_files(self):
        self.put(self.mod, f"{CARDS}/p0_4000/p7.big", b"BIGF")
        self.put(self.mod, "rendering/skate/texlib_9.rpsgl", b"\x89RW4" + bytes(500))
        self.put(self.mod, "fe/loc/nhl_eng_us.db", b"DB" + bytes(30))
        (self.mod / "patch.big").write_bytes(b"EB")
        game = self.game()
        self.assertEqual((game.picture("card", 7), game.picture("skate", 9), game.leagues()), (None, None, {}))

    def test_league_names(self):
        self.put(self.original, "fe/loc/nhl_eng_us.db", language({"NHL": "NHL", "TXT_NHL": "NHL®", "ahl": "AHL"}))
        self.assertEqual(self.game().leagues(), {})
        self.put(self.mod, "fe/loc/nhl_eng_us.db", language({"NHL": "NHL", "txt_nhl": "2020s", "ahl": "2010s"}))
        self.assertEqual(self.game().leagues(), {0: "2020s", 7: "2010s"})
        self.put(self.mod, "fe/loc/nhl_eng_us.db", language(
            {"WHL": "WHL", "TXT_WHL": "TXT_WHL", "elitserien": "SHL", "TXT_ELITE_LEAGUE_ABBREV": "ELITE_LEAGUE_ABBREV",
             "TXT_LEAGUE_NORWAY": "1950s", "Norway": "Norway  League Text",
             "National": "1940s", "International": "1950s"}))
        self.assertEqual(self.game().leagues(), {19: "1950s", 38: "1940s"})

    def test_goalie_gear_names(self):
        self.put(self.mod, "fe/loc/nhl_eng_us.db", language({"KOHO700": "My  Pads", "vaughnv6": "vaughnv6", "busch": "BUSCH®"}))
        update = language({"koho700": "KOHO 700", "vaughnv6": "VAUGHN V6"})
        (self.mod / "patch.big").write_bytes(eb({("fe/loc", "nhl_eng_us.db"): update}))
        names = self.game().gear_names()
        self.assertEqual((names["pads"], names["trapper"]), ({36: "My Pads", 79: "VAUGHN V6"},) * 2)
        self.assertEqual(names["goaliestick"], {37: "BUSCH"})

    def test_folders(self):
        usrdir = self.original.parent / "BLUS31540" / "USRDIR"
        (usrdir / "rendering").mkdir(parents=True)
        self.assertEqual(game_root(usrdir.parent), usrdir)
        with self.assertRaises(FolderError):
            game_root(self.original.parent)
        game = GameFiles(self.mod, self.original / "gone")
        self.assertEqual((list(game.problems), bool(game)), (["original"], True))


class ImagesTest(unittest.TestCase):
    def test_a_quarter_of_the_size(self):
        half = struct.pack("<HHI", RED, BLUE, 0x55550000)  # two rows of red over two of blue
        small = images.quarter(images.Texture("DXT1", 8, 4, half * 2))
        self.assertEqual((small.width, small.height), (2, 1))
        self.assertEqual(images.rows(small)[0][:4], bytes((127, 0, 127, 255)))

    def test_xbox_pictures_are_stored_in_tiles(self):
        # A 64 by 64 picture of DXT1 blocks. Each one's color says where it belongs.
        blocks = {}
        for y in range(16):
            for x in range(16):
                blocks[images._tiled(x, y, 32, 8)] = struct.pack(">HHI", y << 5 | x, 0, 0)
        self.assertEqual(len(blocks), 256)
        body = b"".join(blocks.get(i, bytes(8)) for i in range(max(blocks) + 1))
        fetch = struct.pack(">6I", 1 << 31 | 2 << 22, 1 << 6 | 18, 63 << 13 | 63, 0, 0, 0)
        head = struct.pack(">4sIII", b"XPR2", 0x800 - 12, len(body), 1) + struct.pack(">4sIII", b"TX2D", 52, 52, 0)
        texture = images.read(head.ljust(12 + 52 + 28, b"\0") + fetch + bytes(0x800 - 116) + body)
        self.assertEqual((texture.kind, texture.width, texture.height), ("DXT1", 64, 64))
        self.assertEqual([struct.unpack_from("<H", texture.pixels, i * 8)[0] for i in range(256)],
                         [y << 5 | x for y in range(16) for x in range(16)])


if __name__ == "__main__":
    unittest.main()
