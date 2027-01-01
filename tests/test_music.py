import io
import json
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from editor import music
from editor.dbfile import SaveError
from editor.gamefiles import FolderError, GameFiles
from editor.player_form import EditError


def song(letter, size=40, rate=44100, samples=441000):
    """A song of one block in the game's format."""
    body = letter.encode() * size
    return (music.HEADER + struct.pack(">II", 5 << 24 | 1 << 18 | rate, 4 << 28 | samples)
            + b"\x44" + (len(body) + 4).to_bytes(3, "big") + body + b"\x45\0\0\x04")


def bank(songs):
    """(.sbs, .sbr)"""
    body, starts = bytearray(b"SBKS" + bytes(12)), []
    for one in songs:
        body += bytes(-len(body) % 16)
        starts.append(len(body))
        body += one
    return bytes(body), b"SBKR" + bytes(24) + struct.pack(">I", len(songs)) + b"more" + struct.pack(f">{len(starts)}I", *starts)


def titles(pairs):
    """A titles file: pointers to each text, then the fields."""
    texts, body = [], b""
    at = 8 * len(pairs)
    for title, artist in pairs:
        for name, text in ((b"Artist\0\0", artist), (b"Title\0\0\0", title)):
            texts.append(at + len(body) + 8)
            raw = text.encode() + b"\0"
            body += name + raw + bytes(-len(raw) % 4)
    return struct.pack(f">{len(texts)}I", *texts) + body


def pointed(data, count):
    """The texts as the game finds them."""
    return [data[at:data.index(b"\0", at)].decode() for at in struct.unpack_from(f">{count}I", data)]


CATALOG = [
    {"id": "0A", "kind": "Menu Music", "song": "One", "menu": 1},
    {"id": "0B", "kind": "Team Goal Music", "song": "Horns", "known": {"72": "Known - Band"}},
    {"id": "0C", "kind": "Menu Music", "song": "One", "menu": 1},
]
ORIGINAL = [song("a"), song("b"), song("c", 60)]
TITLES = [("Two", "Duo"), ("One", "Solo")]


class MusicTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for part in ("mod", "original"):
            (self.folder / part / "fe").mkdir(parents=True)
        self.write("original", ORIGINAL)
        for what in (mock.patch.object(music, "catalog", lambda: CATALOG), mock.patch.object(music.shutil, "which", lambda name: None)):
            what.start()
            self.addCleanup(what.stop)
        self.music = music.Music(self.folder / "settings")
        self.read()

    def write(self, part, songs, names=TITLES):
        folder = self.folder / part / music.FOLDER
        folder.mkdir(parents=True, exist_ok=True)
        for name, data in zip((music.SONGS, music.TABLE, music.TITLES), (*bank(songs), titles(names))):
            (folder / name).write_bytes(data)

    def read(self, mod="mod", original="original"):
        self.music.game = GameFiles(mod and self.folder / mod, original and self.folder / original)

    def mod(self, name):
        return self.folder / "mod" / music.FOLDER / name

    def songs(self, part="mod"):
        folder = self.folder / part / music.FOLDER
        found = music.Bank(folder / music.SONGS, folder / music.TABLE)
        return [music.whole_song(found.read(i)) for i in range(len(found.spans))]

    def test_catalog(self):
        real = json.loads(music.CATALOG.read_text(encoding="utf-8"))
        self.assertEqual(len(real), 239)
        self.assertEqual({one["menu"] for one in real if "menu" in one}, set(range(10)))
        self.assertTrue(all(one["kind"] and one["song"] for one in real))

    def test_page(self):
        page = self.music.page()
        self.assertEqual((page["ready"], page["original"], page["player"]), (True, True, False))
        self.assertEqual([(one["slots"], one["title"], one["artist"], one["changed"], one["seconds"]) for one in page["songs"]],
                         [([0, 2], "One", "Solo", False, 10.0), ([1], "Horns", "", False, 10.0)])
        self.read(original=None)
        self.assertFalse(self.music.page()["ready"])
        self.write("mod", [*ORIGINAL, song("d")])  # another game, which the catalog doesn't fit
        self.read()
        self.assertEqual([one["kind"] for one in self.music.page()["songs"]], ["Other"] * 4)
        self.assertFalse(self.music.page()["original"])

    def test_names_of_known_songs(self):
        self.write("mod", [ORIGINAL[0], song("x", 90), ORIGINAL[2]])
        self.read()
        self.assertEqual(self.music.page()["songs"][1]["title"], "")
        self.write("mod", [ORIGINAL[0], song("x", 52), ORIGINAL[2]])
        self.read()
        self.assertEqual([self.music.page()["songs"][1][key] for key in ("title", "artist", "changed")], ["Known", "Band", True])

    def test_put_save_and_restore(self):
        new = song("n", 100, samples=882000)
        self.music.put([0, 2], new + b"rest", "A longer title", "Me")
        self.assertTrue(self.music.dirty)
        self.assertFalse(self.mod(music.SONGS).exists())
        waiting = self.music.page()["songs"][0]
        self.assertEqual((waiting["changed"], waiting["waiting"]), (False, {"title": "A longer title", "artist": "Me", "restored": False, "seconds": 20.0}))
        self.music.save()
        self.read()
        self.assertFalse(self.music.dirty)
        self.assertEqual(self.songs(), [new, ORIGINAL[1], new])
        self.assertEqual(self.songs("original"), ORIGINAL)
        self.assertEqual(pointed(self.mod(music.TITLES).read_bytes(), 4), ["Duo", "Two", "Me", "A longer title"])
        self.assertEqual(len(list(self.mod("").iterdir())), 3)
        page = self.music.page()["songs"][0]
        self.assertEqual((page["title"], page["artist"], page["changed"], page["original"]), ("A longer title", "Me", True, "One - Solo"))

        first = self.mod(music.SONGS).read_bytes()
        self.music.restore([0, 2])
        self.music.put([1], song("z"), "Goal", "")
        self.music.undo([1])
        self.music.save()
        self.read()
        self.assertEqual(self.songs(), ORIGINAL)
        self.assertEqual(music.read_titles(self.mod(music.TITLES).read_bytes()), TITLES)
        self.assertEqual(self.mod(f"{music.SONGS}.bak").read_bytes(), first)
        self.assertEqual(self.mod(music.SONGS).read_bytes(), bank(ORIGINAL)[0])
        self.music.put([1], song("z", 44), "Goal", "")  # the first backup stays, and no other files do
        self.music.save()
        self.read()
        self.assertEqual(self.mod(f"{music.SONGS}.bak").read_bytes(), first)
        self.assertEqual(len(list(self.mod("").iterdir())), 6)
        self.assertEqual(self.music.page()["songs"][1]["title"], "Goal")  # a name only this editor knows

    def test_nothing_changes_if_a_file_is_in_use(self):
        self.write("mod", ORIGINAL)
        self.read()
        self.music.put([0, 2], song("n"), "New", "")
        before = {path.name: path.read_bytes() for path in self.mod("").iterdir()}
        real = music.os.replace

        def replace(old, new):
            if str(new).endswith(music.TABLE) and str(old).endswith(".saving"):
                raise PermissionError(13, "In use")
            real(old, new)
        with mock.patch.object(music.os, "replace", replace), self.assertRaises(SaveError):
            self.music.save()
        self.assertEqual({path.name: path.read_bytes() for path in self.mod("").iterdir()}, before)
        self.assertTrue(self.music.dirty)

    def test_refused(self):
        for data in (b"", b"RIFF" + bytes(60), song("a")[:-6], song("a", rate=22050)):
            with self.assertRaises(EditError):
                self.music.put([0], data, "", "")
        with self.assertRaises(EditError):
            self.music.put([3], song("a"), "", "")
        self.mod("").mkdir(parents=True)
        self.mod(music.SONGS).write_bytes(b"SBKS")
        self.mod(music.TABLE).write_bytes(bank(ORIGINAL)[1])
        self.read()
        self.assertIn("don't belong together", self.music.page()["problem"])
        self.read(mod=None)
        with self.assertRaises(FolderError):
            self.music.put([0], song("a"), "", "")

    def test_titles(self):
        data = titles(TITLES)
        for names in ({0: ("Much longer than that", "Ünïcode")}, {1: ("", "X")}, {0: ("A", "B"), 1: ("Longer one", "Longer two")}):
            new = music.write_titles(data, names)
            wanted = [names.get(i, pair) for i, pair in enumerate(TITLES)]
            self.assertEqual(pointed(new, 4), [text for title, artist in wanted for text in (artist, title)])
            self.assertEqual(len(new) % 4, 0)
        early = struct.pack(">I", struct.unpack_from(">I", data)[0] - 1) + data[4:]  # at the zero before it
        self.assertEqual(pointed(music.write_titles(early, {0: ("New", "Duo")}), 2), ["Duo", "New"])
        with self.assertRaises(EditError):
            music.write_titles(b"nothing", {0: ("A", "B")})

    def test_player(self):
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as files:
            files.writestr("../lib.dll", b"lib")
            files.writestr(f"sub/{music.PLAYER}", b"program")
        self.assertIsNone(self.music.player.path())
        self.music.player.unpack(packed.getvalue())
        self.assertEqual(Path(self.music.player.path()).read_bytes(), b"program")
        self.assertEqual(sorted(p.name for p in self.music.player.folder.iterdir()), sorted(["lib.dll", music.PLAYER]))

    def test_converter(self):
        def run(command, folder, **more):
            self.assertTrue(Path(folder, "input.wav").is_file())
            self.assertTrue(Path(folder, "sx.exe").is_file())
            Path(folder, "output.sps.sps").write_bytes(song("q"))
            return mock.Mock(stdout=b"")
        with mock.patch.object(music, "can_convert", lambda: True), mock.patch.object(music, "_run", run):
            self.assertEqual(music.convert(b"RIFF"), song("q"))
        with mock.patch.object(music, "can_convert", lambda: True), \
                mock.patch.object(music, "_run", lambda *args, **more: mock.Mock(stdout=b"Reading\r\nBad file.\r\n\r\n")):
            with self.assertRaisesRegex(EditError, "Bad file"):
                music.convert(b"RIFF")


if __name__ == "__main__":
    unittest.main()
