import tempfile
import unittest
from pathlib import Path

from editor.dbfile import ChangedOnDisk
from editor.gamefiles import FolderError, GameFiles
from editor.loc import Loc, key_hash
from editor.player_form import EditError
from tests.test_archives import eb
from tests.test_gamefiles import language

TEXTS = {"NHLTeamName_EDM": "Edmonton Oilers®", "TXT_NICKNAME_EDM": "Oilers", "TXT_EMPTY": "", "TXT_LINES": "One\r\nTwo", "ahl": "AHL"}


class LocTest(unittest.TestCase):
    def test_hash(self):  # these are in the game's own file
        self.assertEqual((key_hash("TXT_BOTH"), key_hash("txt_both"), key_hash("SB_GK_SPEED_MED1")), (82862, 82862, 392140))

    def test_read(self):
        loc = Loc(language(TEXTS))
        self.assertEqual(dict(loc.all()), TEXTS)
        self.assertEqual(loc.find(["nhlteamname_edm", "TXT_NONE"]), {"nhlteamname_edm": "Edmonton Oilers®"})
        self.assertEqual(loc.spelled("nhlteamname_edm"), "NHLTeamName_EDM")

    def test_nothing_changed(self):
        data = language(TEXTS)
        loc = Loc(data)
        self.assertEqual(loc.to_bytes(), data)
        loc.edit({"ahl": "OHL"[1:]})
        loc.edit({"ahl": "AHL"})
        self.assertFalse(loc.dirty)

    def test_change_and_add(self):
        loc = Loc(language(TEXTS))
        loc.edit({"nhlteamname_edm": "Oilers Edmonton", "TXT_EMPTY": "Tie", "TXT_LINES": "Two\nOne", "ahl": "", "NHLTeamName_MTL": "Tom"})
        wanted = {**TEXTS, "NHLTeamName_EDM": "Oilers Edmonton", "TXT_EMPTY": "Tie", "TXT_LINES": "Two\r\nOne", "ahl": "", "NHLTeamName_MTL": "Tom"}
        self.assertEqual(dict(loc.all()), wanted)
        again = Loc(loc.to_bytes())
        self.assertEqual(dict(again.all()), wanted)
        self.assertEqual(list(again.rows), sorted(again.rows))
        self.assertEqual(again.to_bytes(), loc.to_bytes())

    def test_refused(self):
        loc = Loc(language(TEXTS))
        for wrong in ({"ahl": "Ж"}, {"ahl": "O" * 4001}, {"O" * 101: "O"}, {" ": "O"}, {"ahl": 5}):
            with self.assertRaises(EditError):
                loc.edit({"TXT_EMPTY": "O", **wrong})
        self.assertFalse(loc.dirty)

    def test_damaged(self):
        with self.assertRaises(ValueError):
            Loc(language(TEXTS)[:-40])


class ModTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.mod, self.original = Path(folder.name) / "mod", Path(folder.name) / "original"
        for root in (self.mod, self.original):
            (root / "fe").mkdir(parents=True)
        self.file = self.mod / "fe/loc/nhl_eng_us.db"

    def put(self, root, texts):
        (root / "fe/loc").mkdir(exist_ok=True)
        (root / "fe/loc/nhl_eng_us.db").write_bytes(language(texts))

    def test_save(self):
        self.put(self.mod, TEXTS)
        before = self.file.read_bytes()
        loc = GameFiles(self.mod).editable_loc()
        loc.edit({"ahl": "OHL"[1:]})
        loc.save()
        self.assertEqual((loc.dirty, Path(f"{self.file}.bak").read_bytes()), (False, before))
        self.assertEqual(Loc(self.file.read_bytes()).find(["ahl"]), {"ahl": "HL"})
        loc.edit({"ahl": "A"})
        self.file.write_bytes(before + b"0")
        with self.assertRaises(ChangedOnDisk):
            loc.save()

    def test_a_mod_without_one_gets_a_copy(self):
        self.put(self.original, TEXTS)
        with self.assertRaises(FolderError):
            GameFiles(None, self.original).editable_loc()
        game = GameFiles(self.mod, self.original)
        game.editable_loc().edit({"ahl": "O"})
        self.assertFalse(self.file.exists())
        game.loc.save()
        self.assertEqual(dict(Loc(self.file.read_bytes()).all()), {**TEXTS, "ahl": "O"})
        self.assertEqual((self.original / "fe/loc/nhl_eng_us.db").read_bytes(), language(TEXTS))

    def test_one_in_an_archive(self):
        (self.mod / "patch.big").write_bytes(eb({("fe/loc", "nhl_eng_us.db"): language(TEXTS)}))
        loc = GameFiles(self.mod).editable_loc()
        self.assertEqual((loc.path, loc.find(["ahl"])), (str(self.file), {"ahl": "AHL"}))

    def test_team_texts(self):
        self.put(self.mod, TEXTS)
        found = {one["of"]: one["text"] for one in GameFiles(self.mod).team_texts("EDM")}
        self.assertEqual((found["NHLTeamName"], found["TXT_NICKNAME"], found["NHLCityName"]), ("Edmonton Oilers®", "Oilers", None))
        self.assertNotIn("X_XLA_TEAM", found)


if __name__ == "__main__":
    unittest.main()
