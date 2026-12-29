import tempfile
import unittest
from pathlib import Path

from editor import fields as f
from editor.player_form import EditError
from editor.roster import Roster
from tests.make_roster import write_roster


class TeamsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = write_roster(Path(folder.name) / "Roster.db")
        self.roster = Roster(str(self.path))
        self.teams = self.roster.team_data

    def raw(self, name):
        return [bytes(r.raw) for r in self.roster.db.get_table(name).records]

    def arts(self, team):
        return [(j["cut"], j["art"], j["variant"]) for j in self.teams.jerseys(team)]

    def store(self):
        """Makes team 174 a custom team with jerseys of several teams, one of them locked."""
        next(r for r in self.roster.db.get_table(f.TEAMS).records if r.get_int("vfEq") == 174).set("RREB", "1")
        table = self.roster.db.get_table(f.JERSEYS)
        for i, art in enumerate((11, 50)):
            r = self.roster.db.new_record(table)
            for code, value in {"mCXg": 174, "tYnx": i, "cVLR": 1, "GDQL": art, "FccT": 3, "ddOX": 3, "UuZg": 6, "vInP": 1}.items():
                r.set(code, str(value))
            self.roster.db.replace_records(table, [*table.records, r])

    def test_data(self):
        before = self.raw(f.TEAMS)
        data = self.teams.edit(0, {"name": "2024 Edmonton Oilers", "abbr": "OIL", "color:1": "#0a0B0c", "rival1": 175, "mask:0:backup": 9})
        self.assertEqual((data["name"], data["abbr"], data["color:0"], data["color:1"], data["rival1"], data["mask:0:backup"]),
                         ("2024 Edmonton Oilers", "OIL", "#ff6603", "#0a0b0c", 175, 9))
        self.assertEqual([a == b for a, b in zip(before, self.raw(f.TEAMS))], [False, True, True, True])
        self.assertEqual((self.roster.teams[0]["name"], self.roster.teams[0]["abbr"]), ("2024 Edmonton Oilers", "OIL"))
        self.roster.db.save()
        self.assertEqual(Roster(str(self.path)).team_data.data(0), data)

    def test_refused_data_changes_nothing(self):
        before = self.raw(f.TEAMS)
        for wrong in ({"name": " "}, {"name": "x" * 60}, {"color:0": "red"}, {"rival1": 90}, {"arena": 8}, {"vfEq": 3}, {"art": -1}, []):
            with self.assertRaises(EditError):
                self.teams.edit(0, {"abbr": "NEW", **wrong} if isinstance(wrong, dict) else wrong)
        self.assertEqual(self.raw(f.TEAMS), before)
        self.assertFalse(self.roster.db.dirty)

    def test_jerseys(self):
        self.assertEqual(self.arts(0), [(1, 11, 0), (1, 11, 1), (0, 11, 4)])
        row = self.teams.jerseys(0)[2]["row"]
        self.teams.edit_jersey(0, row, {"variant": 5, "laces": True})
        r = self.roster.db.get_table(f.JERSEYS).records[row]
        self.assertEqual((r.get_int("FccT"), r.get_int("ddOX"), r.get_int("tWcJ")), (5, 5, 1))
        self.teams.move_jersey(0, row, -1)
        self.teams.move_jersey(0, row, -1)
        self.teams.move_jersey(0, row, -1)
        self.assertEqual(self.arts(0), [(0, 11, 5), (1, 11, 0), (1, 11, 1)])
        with self.assertRaises(EditError):
            self.teams.edit_jersey(1, row, {"laces": False})  # another team's

    def test_add_and_remove_jersey(self):
        self.teams.add_jersey(0, 1, 11, 7)
        added = self.teams.jerseys(0)[-1]
        self.assertEqual((added["variant"], added["called"], added["default"], added["helmetLogo"]), (7, 2, False, True))
        with self.assertRaises(EditError):
            self.teams.add_jersey(0, 1, 11, 7)
        self.teams.add_jersey(1, 0, 5, 0)
        with self.assertRaisesRegex(EditError, "full"):
            self.teams.add_jersey(1, 0, 6, 0)
        self.teams.remove_jersey(0, self.teams.jerseys(0)[0]["row"])
        self.assertEqual(self.arts(0), [(1, 11, 1), (0, 11, 4), (1, 11, 7)])
        orders = [r.get_int("tYnx") for r in self.roster.db.get_table(f.JERSEYS).records if r.get_int("mCXg") == 0]
        self.assertEqual(sorted(orders), [0, 1, 2])
        self.teams.remove_jersey(1, self.teams.jerseys(1)[0]["row"])
        with self.assertRaises(EditError):
            self.teams.remove_jersey(1, self.teams.jerseys(1)[0]["row"])

    def test_stored_jerseys(self):
        self.store()
        self.assertNotIn("1_50_3", self.teams.jersey_owners()["owners"])
        self.assertTrue(self.teams.page(174)["isStorage"])
        count = len(self.raw(f.JERSEYS))
        self.teams.add_jersey(0, 1, 11, 3)
        added = self.teams.jerseys(0)[-1]
        self.assertEqual((added["called"], added["locked"], self.arts(174)), (6, False, [(1, 50, 3)]))
        self.store()  # so it still has jerseys of several teams
        self.teams.remove_jersey(0, self.teams.jerseys(0)[0]["row"])
        self.assertIn((1, 11, 0), self.arts(174))
        self.assertEqual(len(self.raw(f.JERSEYS)), count + 2)

    def test_gear(self):
        home, away, vintage = [j["row"] for j in self.teams.jerseys(0)]
        gear = self.teams.gear(0)["gloves"]
        self.assertEqual((gear["default"], gear["jerseys"]), (2, {home: 2, away: 0, vintage: 3}))
        self.assertEqual([s["only"] for s in gear["sets"]], [None, 11, None, None])
        self.assertEqual(self.teams.gear(0)["helmet"], {**self.teams.gear(0)["helmet"], "default": None, "jerseys": {home: 5, away: None, vintage: None}})

        self.teams.add_gear(0, "gloves", home)
        own = self.teams.gear(0)["gloves"]["jerseys"][home]
        self.assertEqual(own, 7)  # the spare row
        self.teams.color_gear(0, "gloves", own, {"0": "#102030"})
        sets = {s["row"]: s["colors"] for s in self.teams.gear(0)["gloves"]["sets"]}
        self.assertEqual((sets[own][0], sets[own][1:]), ("#102030", sets[2][1:]))
        self.assertEqual(sets[2][0], gear["sets"][2]["colors"][0])
        with self.assertRaisesRegex(EditError, "already"):
            self.teams.add_gear(0, "gloves", home)
        with self.assertRaisesRegex(EditError, "no room"):
            self.teams.add_gear(0, "helmet")
        for bad in ({"9": "#000000"}, {"x": "#000000"}, {"0": "blue"}):
            with self.assertRaises(EditError):
                self.teams.color_gear(0, "gloves", own, bad)
        with self.assertRaises(EditError):
            self.teams.color_gear(1, "gloves", own, {"0": "#000000"})

    def test_remove_gear(self):
        home = self.teams.jerseys(0)[0]["row"]
        before = self.raw(f.TEAM_GEAR)
        self.teams.add_gear(0, "gloves", home)
        self.teams.remove_gear(0, "gloves", [7])
        self.assertEqual(self.raw(f.TEAM_GEAR), before)
        self.teams.remove_gear(0, "gloves", [1])
        with self.assertRaisesRegex(EditError, "default"):
            self.teams.remove_gear(0, "gloves", [0, 2])
        self.assertEqual([s["row"] for s in self.teams.gear(0)["gloves"]["sets"]], [0, 2, 3])

    def test_a_roster_without_jerseys(self):
        teams = Roster(str(write_roster(self.path, skip=(f.JERSEYS, f.TEAM_GEAR)))).team_data
        self.assertEqual((teams.schema()["jersey"], teams.page(0)["jerseys"]), ({}, []))
        with self.assertRaises(EditError):
            teams.add_jersey(0, 1, 1, 1)


if __name__ == "__main__":
    unittest.main()
