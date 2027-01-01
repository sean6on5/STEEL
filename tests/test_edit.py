import tempfile
import unittest
from pathlib import Path

from eadb import calc_crc
from editor.career import Career
from editor.dbfile import ChangedOnDisk, DbFile, SaveError, crc
from editor.player_form import EditError
from editor.roster import Roster
from tests.make_roster import write_career_file, write_roster


class EditTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = write_roster(self.folder / "Roster.db")
        self.roster = Roster(str(self.path))

    def reopened(self):
        self.roster.db.save()
        return Roster(str(self.path))

    def test_checksum_matches_the_original_one(self):
        for data in (b"", b"\0" * 9, bytes(range(256)) * 3):
            self.assertEqual(crc(data), calc_crc(data, len(data)))

    def test_changes_survive_saving(self):
        changes = {"first": "Wäyne", "weight": 200, "born": "1960-12-31", "head": 60122, "draftYear": 1979,
                   "capHit": 8700000, "position": 1, "rookieNHL": True, "rating:dURo": 99, "traits": [27, 1],
                   "stick": 9}
        self.roster.edit(100, changes)
        after = self.reopened().player(100)
        self.assertEqual({key: after["values"][key] for key in changes}, {**changes, "traits": [1, 27]})
        self.assertEqual((after["player"]["pos"], after["player"]["weight"]), ("LW", 200))

    def test_only_the_edited_player_changes(self):
        before = self.roster.player(200)
        self.roster.edit(100, {"first": "W", "traits": [], "stick": 1})
        self.assertEqual(self.reopened().player(200), before)

    def test_saving_keeps_the_original_and_the_end_of_the_file(self):
        original = self.path.read_bytes()
        self.roster.edit(100, {"first": "One"})
        self.roster.db.save()
        self.roster.edit(100, {"first": "Two"})
        self.roster.db.save()
        self.assertEqual((self.folder / "Roster.db.bak").read_bytes(), original)
        self.assertEqual(self.path.read_bytes()[-4:], b"\xdb" * 4)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["Roster.db", "Roster.db.bak"])

    def test_wont_save_over_someone_elses_changes(self):
        self.roster.edit(100, {"first": "Mine"})
        write_roster(self.path)
        self.path.write_bytes(self.path.read_bytes() + b"x")
        with self.assertRaises(ChangedOnDisk):
            self.roster.db.save()
        self.assertTrue(self.roster.db.dirty)
        self.roster.db.save(force=True)
        self.assertEqual(Roster(str(self.path)).player(100)["values"]["first"], "Mine")

    def test_failed_save_is_explained(self):
        self.roster.edit(100, {"first": "X"})
        with self.assertRaisesRegex(SaveError, "Couldn't save"):
            self.roster.db.save(str(self.folder / "gone" / "Roster.db"))
        self.assertTrue(self.roster.db.dirty)

    def test_bad_values_change_nothing(self):
        before = self.roster.player(100)
        for changes in ({"weight": 900}, {"weight": "200"}, {"height": 86}, {"rating:dURo": 100}, {"capHit": 5001},
                        {"born": "1961-02-30"}, {"first": "x" * 99}, {"first": "", "last": " "}, {"traits": [3, 3]},
                        {"traits": [64]}, {"position": 4}, {"rookieNHL": 1}, {"nope": 1}, {"pads": 3},
                        {"color:pads:0": "#ff0000"}, {"jersey": None}, {"first": "Good", "weight": 1}):
            with self.assertRaises(EditError, msg=changes):
                self.roster.edit(100, changes)
        self.assertEqual(self.roster.player(100), before)
        self.assertFalse(self.roster.db.dirty)

    def test_blank_values(self):
        self.roster.edit(100, {"weight": None, "draftYear": None})
        values = self.roster.player(100)["values"]
        self.assertEqual((values["weight"], values["draftYear"]), (None, None))

    def test_number_changes_on_the_main_team_only(self):
        self.roster.edit(100, {"jersey": 9})
        self.assertEqual(self.roster.player(100)["jerseys"], {0: 9, 1: 9})
        self.roster.edit(100, {"jersey": 99, "jersey:1": 11})
        self.assertEqual(self.reopened().player(100)["jerseys"], {0: 99, 1: 11})
        with self.assertRaises(EditError):
            self.roster.edit(100, {"jersey:2": 5})

    @staticmethod
    def shown_styles(roster):
        return {(pid, team): row.get_int("QgFs") for (pid, team), row in roster.places().items()}

    def test_a_style_reaches_the_rows_the_game_shows(self):
        self.assertFalse(self.roster.db.dirty)
        self.roster.edit(100, {"style": 8})
        self.roster.edit(300, {"style": 2})
        after = self.reopened()
        self.assertEqual(self.shown_styles(after), {(100, 0): 8, (100, 1): 8, (300, 1): 2})
        self.assertFalse(after.db.dirty)

    def test_old_styles_on_teams_are_corrected_when_opened(self):
        self.roster.places()[100, 1].set("QgFs", "9")
        after = self.reopened()
        self.assertEqual(self.shown_styles(after)[100, 1], 6)
        self.assertTrue(after.db.dirty)

    def test_numbers_and_captains_of_a_team(self):
        def on(team, roster=self.roster):
            return {m["player"]: (m["jersey"], m["captaincy"]) for m in roster.memberships if m["team"] == team}
        self.assertEqual(on(1), {300: (39, None), 100: (9, "A")})
        self.roster.set_member(1, 300, {"captaincy": "C"})
        self.assertEqual(on(1), {300: (39, "C"), 100: (9, "A")})
        answer = self.roster.set_member(1, 100, {"captaincy": "C", "number": 10})
        self.assertEqual(on(1), {300: (39, "A"), 100: (10, "C")})  # they trade letters
        self.assertEqual(([m["player"] for m in answer["members"]], answer["player"]["jersey"]), ([300, 100], 99))
        self.roster.set_member(1, 300, {"captaincy": None})
        self.roster.set_member(1, 100, {"captaincy": "C"})  # already is
        self.assertEqual(self.roster.set_member(0, 100, {"number": 7})["player"]["jersey"], 7)  # their own team
        again = self.reopened()
        self.assertEqual((on(0, again), on(1, again)), ({100: (7, "C")}, {300: (39, None), 100: (10, "C")}))
        for team, pid, changes in ((0, 300, {"number": 1}), (0, 100, {"number": 100}), (0, 100, {"captaincy": "X"}),
                                   (0, 100, {}), (0, 100, {"team": 1}), (0, 999, {"number": 1})):
            with self.assertRaises(EditError):
                self.roster.set_member(team, pid, changes)

    def test_junior_team_sets_its_league(self):
        self.roster.edit(100, {"junior": 175})
        self.assertEqual(self.roster.find(100).get("AEHM"), "11")
        self.roster.edit(100, {"junior": 0})
        self.assertEqual(self.roster.find(100).get("AEHM"), "1")

    def test_goalie_colors(self):
        self.roster.edit(300, {"color:pads:2": "#12abFF"})
        self.assertEqual(self.reopened().player(300)["values"]["color:pads:2"], "#12abff")
        # The game keeps blue in the first of the three fields and red in the last.
        wear = self.roster._gear[True][300]
        self.assertEqual([wear.get_int(code) for code in ("jssK", "zGwt", "GHIO")], [0xFF, 0xAB, 0x12])

    def test_copying(self):
        self.assertEqual(self.roster.copy(100, [100, 200], ["stick", "traits"]), 1)
        values = self.roster.player(200)["values"]
        self.assertEqual((values["stick"], values["skates"], values["traits"]), (61, 0, [3, 12]))
        with self.assertRaisesRegex(EditError, "Skaters and goalies"):
            self.roster.copy(100, [300], ["stick"])
        with self.assertRaises(EditError):
            self.roster.copy(100, [200], ["first"])
        with self.assertRaises(EditError):
            self.roster.copy(100, [400], ["stick"])  # has no equipment row

    def test_copying_ratings(self):
        before = self.roster.player(200)
        self.assertEqual(self.roster.copy(100, [200], ["ratings"]), 1)
        source, after = self.roster.player(100), self.reopened().player(200)
        ratings = {key for key in source["values"] if key.startswith("rating:")}
        self.assertEqual(len(ratings), 25)
        for key, value in after["values"].items():
            self.assertEqual(value, (source if key in ratings else before)["values"][key], key)
        self.assertEqual(after["player"]["overall"], source["player"]["overall"])
        listed = next(p for p in self.roster.players if p["id"] == 200)
        self.assertEqual(listed["overall"], source["player"]["overall"])

    def test_copying_a_player_style(self):
        self.roster.copy(200, [100], ["style"])
        team_rows = self.roster._roster_rows(100)
        self.assertEqual([r.get_int("QgFs") for r in team_rows], [0, 0])
        self.roster.edit(100, {"position": 3})
        with self.assertRaisesRegex(EditError, "Untick Player Style"):
            self.roster.copy(100, [200], ["ratings", "style"])
        self.assertEqual(self.roster.copy(100, [200], ["ratings"]), 1)

    def test_copying_from_a_player_without_ratings(self):
        self.roster.db.dirty = False
        with self.assertRaisesRegex(EditError, "has no ratings"):
            self.roster.copy(400, [100], ["ratings"])
        self.assertFalse(self.roster.db.dirty)

    def test_copying_a_whole_player(self):
        self.roster.edit(100, {"head": 7, "draftYear": 1979, "capHit": 50000})
        teams = [(r.get_int("dXSB"), r.get_int("XSWT")) for r in self.roster._records("eGlu")]
        keys = ["bio", "appearance", "jersey", "ratings", "style", "traits", "equipment", "draft history", "contract"]
        self.assertEqual(self.roster.copy(100, [200], keys), 1)
        source, after = self.roster.player(100), self.reopened().player(200)
        own = {"proTeam"}
        self.assertEqual({k: v for k, v in after["values"].items() if k not in own},
                         {k: v for k, v in source["values"].items() if k not in own})
        self.assertEqual((after["player"]["last"], after["player"]["team"], after["player"]["freeAgent"]), ("Gretzky", None, True))
        self.assertEqual([(r.get_int("dXSB"), r.get_int("XSWT")) for r in self.roster._records("eGlu")], teams)

    def test_copying_appearance(self):
        before = self.roster.player(200)["values"]
        self.roster.edit(100, {"head": 7})
        self.roster.copy(100, [200], ["head", "card"])
        after = self.roster.player(200)["values"]
        self.assertEqual({k for k in after if after[k] != before[k]}, {"head", "card"})


class CareerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = str(write_career_file(Path(folder.name) / "nhlng.db"))
        self.career = self.open()

    def open(self):
        db = DbFile()
        db.load(self.path)
        return Career(db)

    def row(self, year, **stats):
        return {"row": None, "year": year, "league": "NHL", "team": "EDM", **stats}

    def test_reads_what_is_there(self):
        rows = self.career.rows(100, False)
        self.assertEqual(rows["playoffs"], [])
        self.assertEqual({key: rows["season"][0][key] for key in ("year", "league", "team", "g", "pts", "pm")},
                         {"year": 1980, "league": "NHL", "team": "EDM", "g": 51, "pts": 137, "pm": 15})
        self.assertEqual(self.career.name_of(100), "Wayne Gretzky")

    def test_tables_grow_and_stay_in_player_order(self):
        # Every table is full, as in the game's own file.
        rows = self.career.rows(100, False)["season"]
        rows[0]["g"] = 52
        self.career.set_rows(100, False, {"season": rows + [self.row(1981, g=55, a=109, pts=164, pm=-4)],
                                          "playoffs": [self.row(1981, g=7)]})
        self.career.set_rows(5, False, {"season": [self.row(1901 + n) for n in range(200)]})
        self.career.db.save()
        again = self.open()
        self.assertEqual([(r["year"], r["g"], r["pm"]) for r in again.rows(100, False)["season"]],
                         [(1981, 55, -4), (1980, 52, 15)])
        self.assertEqual(len(again.rows(5, False)["season"]), 200)
        table = again.db.get_table("tsSy")
        ids = [r.get_int("wBIz") for r in table.records]
        self.assertEqual(ids, sorted(ids))
        # A column the page doesn't show is kept.
        self.assertEqual([r.get("vNbh") for r in table.records if r.get("wBIz") == "101"], ["3", "0"])
        self.assertEqual(again.name_of(100), "Wayne Gretzky")  # other tables moved safely

    def test_deleting(self):
        self.career.set_rows(100, False, {"season": []})
        self.career.db.save()
        self.assertEqual(self.open().rows(100, False)["season"], [])

    def test_copying(self):
        self.career.copy(100, [5, 200], False)
        self.career.db.save()
        again = self.open()
        self.assertEqual(again.rows(5, False), again.rows(100, False))
        self.assertEqual(again.rows(200, False), again.rows(100, False))
        self.assertEqual([(r.get("wBIz"), r.get("vNbh")) for r in again.db.get_table("tsSy").records],
                         [("6", "3"), ("101", "3"), ("201", "3")])

    def test_goalie_averages(self):
        self.career.set_rows(300, True, {"season": [self.row(1999, svp=0.937, gaa=1.87, min=3817)]})
        row = self.career.rows(300, True)["season"][0]
        self.assertEqual((row["svp"], row["gaa"], row["min"]), (0.937, 1.87, 3817))

    def test_bad_rows_change_nothing(self):
        before = self.career.rows(100, False)
        for bad in ({"league": "WHA"}, {"team": "TOO-MANY-TEAMS"}, {"pim": 64}, {"pm": -65}, {"g": 1.5}, {"year": 1800}):
            with self.assertRaises(EditError, msg=bad):
                self.career.set_rows(100, False, {"playoffs": [], "season": [{**self.row(1990), **bad}]})
        self.assertEqual(self.career.rows(100, False), before)

    def test_imports_are_trimmed_to_fit(self):
        rows, notes = self.career.fit([self.row(1990, pim=300, pm=-10)], False, "season")
        self.assertEqual((rows[0]["pim"], rows[0]["pm"]), (63, -10))
        self.assertEqual(len(notes), 1)
        self.career.set_rows(100, False, {"season": rows})


if __name__ == "__main__":
    unittest.main()
