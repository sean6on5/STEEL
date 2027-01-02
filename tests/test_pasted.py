import tempfile
import unittest
from pathlib import Path

from editor import pasted
from editor.player_form import EditError
from editor.server import Editor
from editor.settings import Settings
from tests.make_roster import write_career_file, write_roster

HEAD = ["S", "Team", "League", "GP", "G", "A", "TP", "PIM", "+/-", "", "POST", "GP", "G", "A", "TP", "PIM", "+/-"]
SKATER = [
    HEAD,
    ["2020-21", "Green Bay Gamblers", "USHL", "50", "20", "30", "50", "12", "5", "", "Playoffs", "2", "1", "0", "1", "0", "-1"],
    ["2021-22", "Univ. of Michigan “C”", "NCAA", "40", "15", "25", "40", "8", "+12", "", "Playoffs", "", "", "", "", "", ""],
    ["2022-23", "Totals", "NCAA", "38", "18", "20", "38", "10", "−3", "", "", "", "", "", "", "", ""],
    ["", "Boston College", "NCAA", "20", "10", "8", "18", "4", "−5", "", "", "3", "1", "1", "2", "0", "1"],
    ["", "Boston Univ.", "NCAA", "18", "8", "12", "20", "6", "2", "", "", "", "", "", "", "", ""],
    ["2023-24", "Michigan Tech", "NCAA", "-", "-", "-", "-", "-", "-"],
]
GOALIE = [
    ["S", "Team", "League", "GP", "GD", "GAA", "SV%", "GA", "SVS", "SO", "WLT", "TOI"],
    ["2022-23", "Univ. of North Dakota", "NCAA", "30", "33", "2.10", ".921", "63", "735", "4", "20-8-2", "1,800:31"],
    ["2023-24", "Univ. of North Dakota", "NCAA", "10", "33", "3.00", "90.0", "30", "", "0", "", ""],
]
TEAMS = [{"name": "Michigan Wolverines", "abbr": "MICH"}, {"name": "Michigan Tech Huskies", "abbr": "MTU"},
         {"name": "Boston Bruins", "abbr": "BOS"}, {"name": "Boston College Eagles", "abbr": "BCE"}]


class PastedTest(unittest.TestCase):
    def test_skater(self):
        found = pasted.career(SKATER, False, TEAMS)
        self.assertEqual(found["leagues"], [{"name": "USHL", "gp": 52, "as": ""}, {"name": "NCAA", "gp": 81, "as": "NHL"}])
        both, first = found["season"]
        self.assertEqual((first["year"], first["league"], first["team"], first["pm"], first["pts"]), (2022, "NHL", "MICH", 12, 40))
        self.assertEqual((both["team"], both["gp"], both["g"], both["a"], both["pts"], both["pm"], both["pim"]),
                         ("BCE-BU", 38, 18, 20, 38, -3, 10))
        playoffs, = found["playoffs"]
        self.assertEqual((playoffs["year"], playoffs["team"], playoffs["gp"], playoffs["pm"]), (2023, "BCE", 3, 1))

    def test_choices(self):
        found = pasted.career(SKATER, False, TEAMS, {"USHL": "AHL", "NCAA": "", "Else": "NHL"}, {"Green Bay Gamblers": "GB"})
        row, = found["season"]
        self.assertEqual((row["league"], row["team"]), ("AHL", "GB"))
        self.assertEqual(found["teams"], [{"name": "Green Bay Gamblers", "short": "GB"}])

    def test_goalie(self):
        new, old = pasted.career(GOALIE, True, [])["season"]
        self.assertEqual({key: old[key] for key in ("gp", "w", "l", "t", "so", "ga", "sa", "min", "svp", "gaa", "team")},
                         {"gp": 30, "w": 20, "l": 8, "t": 2, "so": 4, "ga": 63, "sa": 798, "min": 1801, "svp": 0.921, "gaa": 2.1, "team": "UND"})
        self.assertEqual((new["sa"], new["min"], new["svp"]), (300, 600, 0.9))

    def test_first_guess_of_leagues(self):
        self.assertEqual(pasted._league_ways({"NHL": 5, "AHL": 3, "NCAA": 40}), {"NHL": "NHL", "AHL": "AHL", "NCAA": ""})
        self.assertEqual(pasted._league_ways({"USHL": 5, "OHL": 30}), {"USHL": "", "OHL": "NHL"})

    def test_team_names(self):
        short = {name: pasted.short_name(name, TEAMS) for name in
                 ("Univ. of Michigan", "Michigan Tech", "Michigan State Univ.", "Boston Univ.", "Univ. of Vermont", "Univ. of Minnesota Duluth")}
        self.assertEqual(list(short.values()), ["MICH", "MTU", "MSU", "BU", "VERM", "UMD"])

    def test_same_table_twice_and_others_on_the_page(self):
        totals = [["League", "GP", "G"], ["NCAA", "500", "500"]]
        self.assertEqual(pasted.read(SKATER + totals + SKATER), pasted.read(SKATER))

    def test_not_a_table(self):
        for table in ([["hello"]], [HEAD], SKATER[1:], [["x"]] * 3000, "text", [[1]]):
            with self.assertRaises(EditError):
                pasted.read(table)
        for table, goalie in ((SKATER, True), (GOALIE, False)):
            with self.assertRaisesRegex(EditError, "this player is a"):
                pasted.career(table, goalie, [])

    def test_editor(self):
        with tempfile.TemporaryDirectory() as folder:
            editor = Editor(Settings(Path(folder) / "settings.json"))
            editor.open(str(write_roster(Path(folder) / "roster.db")))
            with self.assertRaisesRegex(EditError, "nhlng.db"):
                editor.pasted_stats(100, SKATER)
            editor.use_career_file(str(write_career_file(Path(folder) / "nhlng.db")))
            before = editor.career.db.to_bytes()
            heavy = [HEAD, ["2021-22", "Univ. of Michigan", "NCAA", "40", "1", "1", "2", "90", "0"]]
            found = editor.pasted_stats(100, heavy)
            self.assertEqual(found["notes"], ["2021-22 penalty minutes: 90 saved as 63, the game's limit"])
            self.assertEqual(editor.career.db.to_bytes(), before)
            editor.set_career(100, {phase: editor.pasted_stats(100, SKATER)[phase] for phase in ("season", "playoffs")})
            self.assertEqual([row["gp"] for row in editor.career_of(100)["rows"]["season"]], [38, 40])


if __name__ == "__main__":
    unittest.main()
