import unittest
from unittest.mock import patch

from editor import career_tool
from editor.fhm import _straighten, fold, nhl_only
from editor.player_form import EditError
from tests.test_fhm_import import FhmImportTest as Setup


def person(number, first, last, born, goalie=False, gp=100):
    return {"id": number, "first": first, "last": last, "born": born, "goalie": goalie, "from": 1980, "to": 1990,
            "gp": gp, "playoffs": 0, "key": fold(f"{first} {last}"), "lastKey": fold(last)}


class MatcherTest(unittest.TestCase):
    people = [person(1, "Petr", "Svoboda", "1966-02-14"), person(2, "Petr", "Svoboda", "1980-06-20"),
              person(3, "Alex", "Ovechkin", "1985-09-17"), person(4, "Travis", "Sanheim", "1996-03-29"),
              person(5, "Ray", "Bourque", "1960-12-28"), person(6, "New", "Kid", "2000-01-01", gp=0),
              person(7, "Mark", "Messier", "1961-01-18")]

    def find(self, name, born, pos="D"):
        first, last = name.split()
        found, why, _ = career_tool.Matcher(self.people).find({"first": first, "last": last, "born": born, "pos": pos})
        return found and found["id"], why

    def test_matches(self):
        # The year someone was born doesn't matter, the day does.
        self.assertEqual(self.find("Mark Messier", "1983-01-18"), (7, ""))
        self.assertEqual(self.find("Ray Bourque", "1983-12-20"), (5, "birthday"))
        self.assertEqual(self.find("Petr Svoboda", "1985-02-14"), (1, "several"))
        self.assertEqual(self.find("Petr Svoboda", "1985-03-30"), (None, "several"))
        self.assertEqual(self.find("Alexander Ovechkin", "1983-09-17"), (3, "similar"))
        self.assertEqual(self.find("Alexander Ovechkin", "1983-09-18"), (None, "none"))
        self.assertEqual(self.find("Taylor Sanheim", "1996-03-29"), (None, "none"))  # his twin
        self.assertEqual(self.find("New Kid", "2000-01-01"), (None, "none"))  # no career
        self.assertEqual(self.find("Mark Messier", "1983-01-18", "G"), (None, "none"))
        self.assertEqual(self.find("Mark Messier", None), (7, "birthday"))


class CareerToolTest(unittest.TestCase):
    setUpClass, tearDownClass = Setup.__dict__["setUpClass"], Setup.__dict__["tearDownClass"]
    setUp, number = Setup.setUp, Setup.number

    def one(self, pid):
        return next(p for p in self.editor.career_matches()["players"] if p["player"] == pid)

    def test_update(self):
        name = self.editor.roster.full_name(100)
        others = {p["id"]: self.editor.career_of(p["id"])["rows"] for p in self.editor.roster.players if p["id"] != 100}
        roster = self.editor.roster.db.to_bytes()
        answer = self.editor.update_careers({"100": self.number("Messier")})
        self.assertEqual((answer["updated"], answer["notes"]), (1, ["Wayne Gretzky, 1983-84 penalty minutes: 165 saved as 63, the game's limit"]))
        row, = self.editor.career_of(100)["rows"]["season"]
        self.assertEqual((row["year"], row["g"], row["a"], row["team"]), (1984, 37, 64, "EDM"))
        self.assertEqual(self.editor.career_of(100)["rows"]["playoffs"], [])
        self.assertEqual({pid: self.editor.career_of(pid)["rows"] for pid in others}, others)
        self.assertEqual((self.editor.roster.db.to_bytes(), self.editor.roster.full_name(100)), (roster, name))

    def test_what_is_up_to_date(self):
        self.editor.import_person(self.number("Messier"), 1984, ["bio"], 100, same_age=True)
        before = self.one(100)
        self.assertEqual((before["person"]["last"], before["why"], before["same"]), ("Messier", "", False))
        self.editor.update_careers({"100": before["person"]["id"]})
        self.assertTrue(self.one(100)["same"])
        self.editor.save()
        self.editor.use_career_file(self.editor.career.db.path)
        self.assertTrue(self.one(100)["same"])

    def test_only_the_nhl(self):
        ahl = {"year": 1983, "league": "AHL", "team": "", "gp": 9, "g": 1, "a": 1, "pts": 2}
        real = self.library.stats
        messier, starter = self.number("Messier"), self.number("Starter")
        def stats(number):
            if number == starter:
                return {"season": [ahl], "playoffs": []}
            found = real(number)
            return {**found, "season": [ahl, *found["season"]]}
        def nhl_stats(numbers):
            return {number: nhl_only(stats(number)) for number in numbers}
        with patch.object(self.library, "nhl_stats", nhl_stats), patch.object(self.library, "stats", stats):
            self.editor.import_person(messier, 1984, ["bio"], 100, same_age=True)
            self.assertEqual((self.one(100)["person"]["gp"], self.one(100)["person"]["from"]), (73, 1983))
            self.assertEqual([p["last"] for p in self.editor.suggest(100, "s")], ["Messier"])
            self.assertEqual([row["league"] for row in self.editor.fhm_stats(100, messier)["season"]], ["NHL"])
            self.editor.update_careers({"100": messier})
            self.assertEqual([row["league"] for row in self.editor.career_of(100)["rows"]["season"]], ["NHL"])
            self.assertTrue(self.one(100)["same"])
            with self.assertRaises(EditError):
                self.editor.update_careers({"100": starter})
            self.editor.import_person(starter, 1984, ["bio"], 100)
            self.assertEqual((self.one(100)["person"], self.one(100)["notNhl"], self.one(100)["same"]), (None, True, False))

    def test_clear(self):
        others = {p["id"]: self.editor.career_of(p["id"])["rows"] for p in self.editor.roster.players if p["id"] != 100}
        self.assertTrue(self.one(100)["stored"])
        self.editor.clear_careers([100])
        self.assertEqual(self.editor.career_of(100)["rows"], {"season": [], "playoffs": []})
        self.assertFalse(self.one(100)["stored"])
        self.assertEqual({pid: self.editor.career_of(pid)["rows"] for pid in others}, others)
        self.editor.save()
        self.editor.use_career_file(self.editor.career.db.path)
        self.assertEqual(self.editor.career_of(100)["rows"], {"season": [], "playoffs": []})

    def test_refusals_change_nothing(self):
        before = self.editor.career.db.to_bytes()
        for picks in ({}, None, {"100": 9999}, {"987654": self.number("Messier")}, {"100": self.number("Pads")}):
            with self.assertRaises(EditError):
                self.editor.update_careers(picks)
        for players in ([], None, "100", [987654], ["100"]):
            with self.assertRaises(EditError):
                self.editor.clear_careers(players)
        self.assertEqual(self.editor.career.db.to_bytes(), before)


class StraightenTest(unittest.TestCase):
    def test_only_the_broken_season(self):
        def rows(year, plus):
            return [{"year": year, "leagueid": "0", "g": "8", "a": "34", "pim": "12", "+/-": plus, "ppg": "10", "shg": "2", "sha": "0",
                     "sog": "15", "sb": "75"} for _ in range(25)]
        good, bad = rows("2022", "12"), rows("2023", "42")
        _straighten(good + bad)
        self.assertEqual((good[0]["+/-"], good[0]["sog"]), ("12", "15"))
        self.assertEqual([bad[0][key] for key in ("+/-", "pim", "ppg", "shg", "sog")], ["12", "10", "2", "0", "75"])
