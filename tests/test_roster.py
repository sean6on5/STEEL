import random
import tempfile
import unittest
from pathlib import Path

from eadb import read_bits, write_bits
from editor.roster import Roster, RosterError
from tests.make_roster import write_roster


class RosterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.roster = Roster(str(write_roster(Path(cls.folder.name) / "Roster.db")))
        cls.players = {p["id"]: p for p in cls.roster.players}

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_player_values_are_the_ones_the_game_shows(self):
        gretzky = self.players[100]
        self.assertEqual(gretzky["overall"], 99)
        self.assertEqual(gretzky["height"], 72)
        self.assertEqual(gretzky["weight"], 185)
        self.assertEqual(gretzky["born"], "1961-01-26")
        self.assertEqual((gretzky["pos"], gretzky["hand"], gretzky["nation"]), ("C", "L", "Canada"))

    def test_team_status(self):
        self.assertEqual(self.players[100]["team"], 0)
        self.assertEqual((self.players[200]["team"], self.players[200]["freeAgent"]), (None, True))
        self.assertEqual((self.players[400]["team"], self.players[400]["freeAgent"]), (None, False))

    def test_missing_values_are_blank(self):
        self.assertIsNone(self.players[200]["weight"])
        self.assertIsNone(self.players[400]["nation"])
        self.assertIsNone(self.players[400]["overall"])

    def test_unused_slots_are_left_out(self):
        self.assertNotIn(500, self.players)
        self.assertEqual(self.roster.empty_slots, 1)

    def test_player_on_two_teams(self):
        rows = [(m["team"], m["jersey"], m["captaincy"]) for m in self.roster.memberships if m["player"] == 100]
        self.assertEqual(rows, [(0, 99, "C"), (1, 9, "A")])

    def test_teams_and_leagues(self):
        oilers, karpat, ska = self.roster.teams
        self.assertEqual((oilers["league"], oilers["arena"], oilers["colors"][0]), ("0", 7, "#ff6603"))
        self.assertIsNone(karpat["arena"])  # points at an arena that isn't there
        self.assertEqual(karpat["name"], "Oulun Kärpät")
        self.assertEqual([lg["name"] for lg in self.roster.leagues],
                         ["NHL", "Finland (Liiga)", "Added league 22"])

    def test_ratings_use_the_right_layout(self):
        def flat(pid):
            return {r["name"]: r["value"] for g in self.roster.ratings(pid) for r in g["ratings"]}
        self.assertEqual(flat(100)["Passing"], 98)
        self.assertEqual(flat(300)["Glove high"], 76)
        self.assertEqual(self.roster.ratings(400), [])
        self.assertIsNone(self.roster.ratings(12345))

    def test_bad_files_are_explained(self):
        folder = Path(self.folder.name)
        for name, data in {"text.db": b"hello", "empty.db": b"", "cut.db": b"DB\0\x08" + bytes(12)}.items():
            (folder / name).write_bytes(data)
            with self.assertRaisesRegex(RosterError, "isn't a roster"):
                Roster(str(folder / name))
        with self.assertRaisesRegex(RosterError, "Missing tables: Arenas"):
            Roster(str(write_roster(folder / "partial.db", skip=("StEO",))))
        with self.assertRaisesRegex(RosterError, "Couldn't open"):
            Roster(str(folder / "gone.db"))


class BitsTest(unittest.TestCase):
    def test_read_returns_what_write_stored(self):
        rng = random.Random(94)
        for _ in range(2000):
            data = bytearray(rng.randbytes(16))
            offset, count = rng.randrange(90), rng.randrange(1, 33)
            value = rng.getrandbits(count)
            write_bits(data, offset, count, value)
            self.assertEqual(read_bits(data, offset, count), value)


if __name__ == "__main__":
    unittest.main()
