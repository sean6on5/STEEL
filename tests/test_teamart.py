import struct
import tempfile
import unittest
from pathlib import Path

from editor import archives, images, masks, menuart, rpsgl, teamart
from editor.gamefiles import ART, GameFiles
from editor.images import ImageError, Texture
from tests.test_archives import bigf
from tests.test_gamefiles import dds

RED, CLEAR = (255, 0, 0, 255), (0, 0, 0, 0)


def packed(kind, width, height, block=1):
    """A DXT picture of one color, with all its smaller copies."""
    levels = []
    while True:
        levels.append(Texture(kind, width, height, bytes([block]) * Texture.size(kind, width, height)))
        if width == height == 1:
            break
        width, height = max(1, width // 2), max(1, height // 2)
    levels[0].copies = levels[1:]
    return levels[0]


def menu(size, color):
    return bigf({"0": b"Apt Data", "2": dds(size, size, [color] * size * size), "1": b"Apt constant"})


class TeamArtTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.mod, self.original = Path(folder.name) / "mod", Path(folder.name) / "original"
        for root in (self.mod, self.original):
            (root / "rendering").mkdir(parents=True)
        self.put_file(self.original, "rendering/sock/sock_1_4_0_cm.rpsgl", rpsgl.single("sock_1_4_0_cm", packed("DXT1", 16, 8)))
        self.put_file(self.original, "rendering/logo/texlib_4_1_0.rpsgl", rpsgl.single("logo_4_1_0_0", packed("DXT5", 16, 8)))
        self.put_file(self.original, f"{ART}/teamlogos/t4.big", menu(8, CLEAR))

    @staticmethod
    def put_file(root, path, data):
        path = root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def game(self):
        return GameFiles(self.mod, self.original)

    def slot(self, what, numbers, key):
        return next(s for s in teamart.about(self.game(), what, numbers) if s["key"] == key)

    def test_a_uniform_texture_is_added_then_replaced(self):
        before = (self.original / "rendering/sock/sock_1_4_0_cm.rpsgl").read_bytes()
        self.assertEqual(self.slot("uniform", [1, 4, 0], "uniformsocks")["from"], "original")
        path, replaced, made_from = teamart.put(self.game(), "uniformsocks", [1, 4, 0], masks.to_dds(packed("DXT1", 32, 16, 7)))
        self.assertEqual((Path(path).relative_to(self.mod).as_posix(), replaced, made_from),
                         ("rendering/sock/sock_1_4_0_cm.rpsgl", False, None))
        now = self.slot("uniform", [1, 4, 0], "uniformsocks")
        self.assertEqual((now["from"], now["width"], now["height"]), ("mod", 32, 16))
        self.assertTrue(teamart.put(self.game(), "uniformsocks", [1, 4, 0], masks.to_dds(packed("DXT1", 16, 8, 9)))[1])
        self.assertTrue(Path(path + ".bak").exists())
        self.assertEqual((self.original / "rendering/sock/sock_1_4_0_cm.rpsgl").read_bytes(), before)
        data, name = teamart.export(self.game(), "uniformsocks", [1, 4, 0])
        self.assertEqual((data, name), (masks.to_dds(packed("DXT1", 16, 8, 9)), "sock_1_4_0_cm.dds"))

    def test_layers_for_the_3d_model(self):
        (sock,) = teamart.layers(self.game(), "uniformsocks", [1, 4, 0])
        self.assertEqual((sock.kind, sock.width, 1 + len(sock.copies)), ("DXT1", 16, 5))
        self.assertEqual(teamart.layers(self.game(), "uniformsocks", [1, 4, 0], widest=8)[0].width, 8)
        self.assertIsNone(teamart.layers(self.game(), "uniformsocks", [1, 5, 0]))
        self.assertIsNone(teamart.layers(self.game(), "uniformpants", [1, 4, 0]))
        # An imported one shows right away, from the mod.
        teamart.put(self.game(), "uniformsocks", [1, 4, 0], masks.to_dds(packed("DXT1", 32, 16, 7)))
        self.assertEqual(teamart.layers(self.game(), "uniformsocks", [1, 4, 0])[0].width, 32)

    def test_a_new_jersey_starts_from_the_closest(self):
        path, replaced, made_from = teamart.put(self.game(), "uniformhelmet", [1, 230, 2], masks.to_dds(packed("DXT5", 16, 8, 5)))
        self.assertEqual((Path(path).name, replaced, made_from), ("texlib_230_1_2.rpsgl", False, "texlib_4_1_0"))
        data = Path(path).read_bytes()
        (texture,) = rpsgl.textures(data)
        self.assertEqual(texture.name, "logo_230_1_2_0")
        self.assertEqual(rpsgl.picture(data, texture.index).pixels, packed("DXT5", 16, 8, 5).pixels)

    def test_each_file_is_a_group(self):
        slots = teamart.about(self.game(), "uniform", [1, 4, 0])
        self.assertEqual(list(dict.fromkeys(s["file"] for s in slots)), [
            "jerseys/jersey_1_4_0.big", "jersey/texlib_1_4_0.rpsgl", "jersey/name_1_4_0_cm.rpsgl",
            "pant/texlib_1_4_0.rpsgl", "sock/sock_1_4_0_cm.rpsgl", "logo/texlib_4_1_0.rpsgl"])

    def test_copies_a_piece(self):
        path, replaced = teamart.copy(self.game(), "uniformhelmet", [1, 4, 0], [1, 4, 11])
        self.assertEqual((Path(path).name, replaced), ("texlib_4_1_11.rpsgl", False))
        data = Path(path).read_bytes()
        (texture,) = rpsgl.textures(data)
        self.assertEqual((texture.name, rpsgl.picture(data, texture.index).pixels), ("logo_4_1_11_0", packed("DXT5", 16, 8).pixels))
        self.assertTrue(teamart.copy(self.game(), "uniformhelmet", [1, 4, 0], [1, 4, 11])[1])
        for source in ([1, 9, 9], [1, 4, 11]):
            with self.assertRaises(ImageError):
                teamart.copy(self.game(), "uniformhelmet", source, [1, 4, 11])

    def test_copies_files_with_an_old_size_for_the_names(self):
        path = self.original / "rendering/logo/texlib_4_1_0.rpsgl"
        good = path.read_bytes()
        data = bytearray(good)
        names = struct.unpack_from(">I", data, 0x30)[0] + 2 * 24 + 8
        struct.pack_into(">I", data, names, struct.unpack_from(">I", data, names)[0] - 9)
        path.write_bytes(data)
        self.assertEqual(rpsgl.renamed(bytes(data), lambda name: name), good)
        copied = Path(teamart.copy(self.game(), "uniformhelmet", [1, 4, 0], [1, 5, 0])[0]).read_bytes()
        self.assertEqual(copied, rpsgl.single("logo_5_1_0_0", packed("DXT5", 16, 8)))

    def test_other_formats_become_the_one_of_the_destination(self):
        for new in (packed("DXT3", 16, 8, 0xAA), images.plain(packed("DXT1", 16, 8, 0xAA))):
            path = teamart.put(self.game(), "uniformsocks", [1, 4, 0], masks.to_dds(new))[0]
            data = Path(path).read_bytes()
            (texture,) = rpsgl.textures(data)
            self.assertEqual((texture.kind, texture.copies), ("DXT1", 5))
            self.assertEqual(images.rows(rpsgl.picture(data, texture.index)), images.rows(new, alpha=False))
            self.assertEqual(teamart.kind(self.game(), "uniformsocks", [1, 4, 0]), "DXT1")
        self.assertEqual(teamart.kind(self.game(), "logomain", [4]), "BGRA")

    def test_crowd_textures(self):
        def crowd(name, block):
            self.put_file(self.original, f"rendering/crowd/{name}_cm.rpsgl", rpsgl.single(f"{name}_cm", packed("DXT1", 16, 8, block)))
        for name, block in (("team_4_0", 1), ("team_4_1", 2), ("prop_team_0_4", 3), ("prop_team_1_4", 4), ("team_998_0", 5), ("prop_team_1_998", 6)):
            crowd(name, block)
        game = self.game()
        self.assertEqual([slot["from"] for slot in teamart.about(game, "crowd", [4])], ["original"] * 4)
        self.assertEqual(teamart.crowds(game), {4: list(teamart.SLOTS["crowd"]), 998: ["crowdclothes", "crowdoutdoor"]})
        # Each goes under the other number, outside and inside, and the number for its sort stays.
        for key, name, block in (("crowdclothes", "team_12_0", 1), ("crowdjerseys", "team_12_1", 2), ("crowdprops", "prop_team_0_12", 3), ("crowdoutdoor", "prop_team_1_12", 4)):
            path, replaced = teamart.copy(self.game(), key, [4], [12])
            self.assertEqual((Path(path).relative_to(self.mod).as_posix(), replaced), (f"rendering/crowd/{name}_cm.rpsgl", False))
            data = Path(path).read_bytes()
            (texture,) = rpsgl.textures(data)
            self.assertEqual((texture.name, rpsgl.picture(data, texture.index).pixels), (f"{name}_cm", packed("DXT1", 16, 8, block).pixels))
        # One for a number without files, in another format and size.
        path, replaced, made_from = teamart.put(self.game(), "crowdoutdoor", [20], masks.to_dds(packed("DXT5", 32, 16, 0xFF)))
        self.assertEqual((Path(path).name, replaced, made_from), ("prop_team_1_20_cm.rpsgl", False, None))
        (texture,) = rpsgl.textures(Path(path).read_bytes())
        self.assertEqual((texture.name, texture.kind, texture.width), ("prop_team_1_20_cm", "DXT1", 32))
        self.assertEqual(teamart.export(self.game(), "crowdprops", [12])[1], "prop_team_0_12_cm.dds")
        with self.assertRaisesRegex(ImageError, "shape"):
            teamart.put(self.game(), "crowdprops", [4], masks.to_dds(packed("DXT1", 16, 16)))

    def test_wrong_pictures_change_nothing(self):
        for key, numbers, new, reason in (
                ("uniformsocks", [1, 4, 0], packed("DXT1", 16, 16), "shape"),
                ("logomain", [4], packed("DXT1", 16, 16), "8 × 8")):
            with self.assertRaisesRegex(ImageError, reason):
                teamart.put(self.game(), key, numbers, masks.to_dds(new))
        with self.assertRaisesRegex(ImageError, "isn't a DDS"):
            teamart.put(self.game(), "uniformsocks", [1, 4, 0], b"PNG")
        self.assertEqual([p for p in self.mod.rglob("*") if p.is_file()], [])
        with self.assertRaises(LookupError):
            teamart.find("logomain", [1, 2, 3])

    def test_a_logo_keeps_the_rest_of_its_archive(self):
        for new in (dds(8, 8, [RED] * 64), masks.to_dds(images.plain(packed("DXT5", 8, 8)))):
            path = teamart.put(self.game(), "logomain", [4], new)[0]
            data = Path(path).read_bytes()
            inside = {name: data[at:at + size] for name, (at, size) in archives.listing(data).items()}
            self.assertEqual((inside["0"], inside["1"]), (b"Apt Data", b"Apt constant"))
            self.assertEqual(menuart.picture(data).pixels, images.read(new).pixels)
        self.assertTrue(teamart.png(self.game(), "logomain", [4]).startswith(b"\x89PNG"))

    def test_uncompressed_pictures_in_other_orders(self):
        def plain(bits, masks_, pixel, flags=0x40):
            head = b"DDS " + struct.pack("<7I", 124, 0x1007, 1, 1, 0, 0, 0) + bytes(44)
            return images.read(head + struct.pack("<II4s5I", 32, flags, b"", bits, *masks_) + bytes(20) + pixel).pixels
        self.assertEqual(plain(24, (0xFF0000, 0xFF00, 0xFF, 0), b"\1\2\3"), b"\1\2\3\xff")
        self.assertEqual(plain(32, (0xFF, 0xFF00, 0xFF0000, 0xFF000000), b"\1\2\3\4", 0x41), b"\3\2\1\4")
        self.assertEqual(plain(32, (0xFF0000, 0xFF00, 0xFF, 0), b"\1\2\3\0"), b"\1\2\3\xff")

    def test_smaller_copies_are_averages(self):
        whole = images.shrunk(images.read(dds(2, 2, [RED, RED, CLEAR, CLEAR])))
        self.assertEqual(whole.copies[0].pixels, bytes((0, 0, 127, 127)))


if __name__ == "__main__":
    unittest.main()
