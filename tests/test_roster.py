import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from editor import roster
from editor.overall import estimate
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
        self.assertEqual(self.roster.empty_slots, [500])

    def test_player_on_two_teams(self):
        rows = [(m["team"], m["jersey"], m["captaincy"]) for m in self.roster.memberships if m["player"] == 100]
        self.assertEqual(rows, [(0, 99, "C"), (1, 9, "A")])

    def test_teams_and_leagues(self):
        oilers, karpat, *_ = self.roster.teams
        self.assertEqual((oilers["league"], oilers["arena"], oilers["colors"][0]), ("0", 7, "#ff6603"))
        self.assertIsNone(karpat["arena"])  # points at an arena that isn't there
        self.assertEqual(karpat["name"], "Oulun Kärpät")
        self.assertEqual([lg["name"] for lg in self.roster.leagues],
                         ["NHL", "AHL", "Sweden (SHL)", "Finland (Liiga)", "Germany (DEL)", "Czech Republic (ELH)", "Switzerland (NLA)",
                          "Champions Hockey League", "International", "OHL", "QMJHL", "WHL", "Top Prospects", "Custom teams",
                          "Winter Classic", "Added league 22"])
        self.assertEqual([lg["number"] for lg in self.roster.leagues], [*range(15), 22])
        self.assertEqual([o["label"] for o in self.roster.schema()["team"]["fields"]["league"]["options"]][7:],
                         ["7: Champions Hockey League", "8: International", "9: OHL", "10: QMJHL", "11: WHL", "12: Top Prospects",
                          "13: Custom teams", "14: Winter Classic", "22: Added league 22", "15: None"])

    def test_team_gear(self):
        gear = self.roster.team_gear(0)
        self.assertEqual((len(gear["gloves"]), gear["gloves"][0], gear["gloves"][8]), (9, "#030405", "#000006"))
        self.assertEqual(gear["helmet"][0], "#090000")  # no variant 0
        self.assertEqual(self.roster.team_gear(1), {})

    def test_goalie_gear_names(self):
        lists = self.roster._worn_lists({"pads": [22, 79, 80, 81]}, {"pads": {80: "VAUGHN", 81: "koho", 5: "Not in the game"}}, {})
        self.assertEqual([(o["value"], o["label"]) for o in lists["goaliePads"]],
                         [(81, "koho (#81)"), (80, "VAUGHN (#80)"), (22, "#22"), (79, "#79")])
        self.assertEqual([o.get("brand") for o in lists["goaliePads"]], ["koho", "Vaughn", None, None])
        self.assertEqual([roster._brand(name) for name in ("BRIAN'S G-Netik", "SHER-WOOD T100", "CCM 500", "Bauer Reactor")],
                         ["Brian's", "Sherwood", "CCM", "Bauer"])
        own = {"goaliepad": [{"value": 22, "label": "TPS", "brand": "TPS"}, {"value": 80, "label": "Eddie Lack"},
                             {"value": 9, "label": "Not in the game"}]}
        lists = self.roster._worn_lists({"pads": [22, 79, 80]}, {"pads": {80: "VAUGHN"}}, own)
        self.assertEqual([(o["value"], o["label"], o.get("brand")) for o in lists["goaliePads"]],
                         [(80, "Eddie Lack (#80)", None), (22, "TPS (#22)", "TPS"), (79, "#79", None)])

    def test_leagues_made_from_nhl_teams(self):
        def team(number, group):
            return SimpleNamespace(get_int={"xMjj": number, "iIBl": group}.get)
        # As in a mod with a league for each decade, and the teams it doesn't use in league 15.
        teams = [team(0, 0), team(1, 0), team(8, 0), team(3, 16), team(15, 7), team(15, 20), team(15, 48), team(22, 0),
                 team(14, 0)]
        self.assertTrue(roster._numbered(teams))
        keys = [roster._league_key(t, True) for t in teams]
        self.assertEqual(keys, ["0", "7", "38", "16", "none", "none", "48", "added-22", "game-14"])
        self.assertEqual([roster._league_label(key)[1] for key in sorted(set(keys), key=roster._league_sort)], [
            "NHL", "AHL", "Finland (Liiga)", "International", "Winter Classic", "Added league 22", "(none)", "Custom and EASHL"])
        # A spare custom team, or one of another league, can be moved too.
        self.assertEqual([roster._league_key(t, True) for t in (team(8, 48), team(8, 16))], ["38", "38"])
        # The original's numbers count, but not those of a converter that puts everyone but the NHL in 15.
        self.assertTrue(roster._numbered([team(0, 0), team(1, 7), team(9, 20)]))
        converted = [team(0, 0), team(15, 7), team(1, 35)]
        self.assertFalse(roster._numbered(converted))
        self.assertEqual([roster._league_key(t, False) for t in converted], ["0", "7", "35"])

    def test_ratings_use_the_right_layout(self):
        self.assertEqual(self.roster.player(100)["values"]["rating:dURo"], 98)
        self.assertEqual(self.roster.player(300)["values"]["rating:qrTD"], 76)
        self.assertNotIn("rating:dLlV", self.roster.player(300)["values"])
        self.assertNotIn("rating:dURo", self.roster.player(400)["values"])

    def test_overall_comes_from_the_ratings(self):
        self.assertEqual(self.players[200]["overall"], 1)
        self.assertEqual(estimate(lambda code: 80, 0), estimate(lambda code: 80, 2))
        self.assertGreater(estimate(lambda code: 90, 4), estimate(lambda code: 80, 4))
        self.assertIsNone(estimate(lambda code: None, 3))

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


if __name__ == "__main__":
    unittest.main()
