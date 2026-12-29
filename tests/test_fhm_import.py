import tempfile
import unittest
from pathlib import Path

from editor import convert, fhm_import
from editor.fhm import SKILLS, STARS, Library
from editor.player_form import EditError
from editor.server import Editor
from editor.settings import Settings
from tests.make_roster import write_career_file, write_roster
from tests.test_fhm import SKATER

COLUMNS = ("PlayerId", *SKILLS, *STARS)
MASTER = ("PlayerId;First Name;Last Name;Height;Weight;Date Of Birth;Birthcity;Birthstate;"
          "Nationality_One;Nationality_Two;Hand\n")


def rated(number, place, stars, potential, skill=12, **skills):
    values = {name: 0 if name == "g" else 5 if name in ("ld", "rd", "lw", "c", "rw") else skill for name in SKILLS}
    values.update({place: 20, "ability": stars, "potential": potential, **skills})
    return ";".join(str(x) for x in (number, *(values[name] for name in COLUMNS[1:]))) + "\n"


def export(folder, name, **files):
    place = folder / name
    place.mkdir(parents=True)
    files = {"league_data": "LeagueId;Name;Abbr\n0;National;NHL\n", "team_data": "TeamId;LeagueId;Abbr\n19;0;EDM\n",
             "draft_index": "DraftId;Draft Name\n0;NHL Entry Draft\n3;QMJHL Entry Draft\n", **files}
    for file, text in files.items():
        (place / f"{file}.csv").write_text(text, encoding="utf-8")


class FhmImportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.root = Path(cls.folder.name)
        header = ";".join(COLUMNS) + "\n"
        old = "7;Mark;Messier;73;210;1961-1-18;Edmonton;AB;Canada;;Left\n8;Slow;Starter;70;180;1965-02-28;Oslo;ON;Norway;;Right\n"
        export(cls.root / "exports", "1983-1984.lg", player_master=MASTER + old,
               player_ratings=header + rated(7, "lw", 4.5, 5, skill=18) + rated(8, "ld", 0.5, 1),
               player_skater_retired_career_stats_rs=SKATER + "7;1983;19;0;73;37;64;165;40;7;4;7;219\n"
                                                              "8;1983;19;0;1;0;0;0;0;0;0;0;0\n")
        export(cls.root / "exports", "1985-1986.lg", player_master=MASTER + old
               + "9;New;Kid;69;400;1968-02-29;Moscow;SK;Russia;;Not Set\n10;Far;Away;69;170;1960-02-01;Oslo;OSL;Norway;;Left\n"
                 "11;Big;Pads;75;200;1964-05-05;Boston;MA;United States;Czechia;Left\n",
               player_ratings=header + rated(7, "c", 4, 4, skill=15) + rated(9, "rw", 1, 4) + rated(10, "c", 1, 1)
               + rated(11, "g", 3, 3.5),
               player_skater_retired_career_stats_rs=SKATER + "7;1983;19;0;73;37;64;165;40;7;4;7;219\n"
                                                              "8;1983;19;0;1;0;0;0;0;0;0;0;0\n",
               draft_info="PlayerId;DraftId;Year;Round;Pick;Overall;Tam;Picked From\n"
                          "7;0;1979;3;10000;48;19;-1\n7;3;1978;1;1;1;55;-1\n")
        cls.library = Library(cls.root / "exports", cls.root / "careers.db")
        cls.library.start()
        cls.library.thread.join(30)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        folder = Path(self.work.name)
        self.editor = Editor(Settings(folder / "settings.json"), library=self.library)
        self.editor.open(str(write_roster(folder / "roster.db")))
        self.editor.use_career_file(str(write_career_file(folder / "nhlng.db")))

    def number(self, last):
        self.assertEqual(self.library.status()["state"], "ready", self.library.status())
        return next(p["id"] for p in self.library.people if p["last"] == last)

    def test_who_is_kept(self):
        # Prospects are kept without a career. Others need one.
        self.assertEqual(sorted(p["last"] for p in self.library.people), ["Kid", "Messier", "Pads", "Starter"])
        kid = next(p for p in self.library.people if p["last"] == "Kid")
        self.assertEqual((kid["from"], kid["to"], kid["gp"], kid["pos"]), (1985, 1986, 0, 2))
        # The career import only offers people with one.
        self.assertEqual(self.library.suggest("New", "Kid", "", False), [])
        self.assertEqual(len(self.library.suggest("New", "Kid", "", False, everyone=True)), 1)

    def test_seasons(self):
        found = self.editor.fhm_person(self.number("Messier"))
        self.assertEqual([(s["year"], s["position"]) for s in found["seasons"]], [(1984, 1), (1986, 0)])
        self.assertEqual(found["year"], 1984)  # his best
        self.assertEqual((found["bio"]["born"], found["sameAge"]), ("1961-01-18", "1993-01-18"))
        self.assertEqual(self.editor.fhm_person(self.number("Messier"), 1986)["attributes"]["position"], 0)

    def test_over_a_player(self):
        pid = self.editor.import_person(self.number("Messier"), 1984, ["bio", "attributes", "career"], 100, same_age=True)
        self.assertEqual(pid, 100)
        after = self.editor.roster.player(100)
        self.assertEqual((after["player"]["first"], after["player"]["pos"], after["player"]["born"]),
                         ("Mark", "LW", "1993-01-18"))
        self.assertEqual(after["values"]["draftYear"], 1979)
        self.assertEqual(after["values"]["traits"], [3, 12])  # left alone
        self.assertGreater(after["player"]["overall"], 85)
        row, = self.editor.career_of(100)["rows"]["season"]
        self.assertEqual((row["year"], row["g"], row["a"]), (1984, 37, 64))

    def test_only_what_was_asked(self):
        before = self.editor.roster.player(100)["values"]
        self.editor.import_person(self.number("Messier"), 1986, ["attributes"], 100)
        after = self.editor.roster.player(100)["values"]
        self.assertNotEqual(after["rating:AdEb"], before["rating:AdEb"])
        self.assertEqual((after["first"], after["born"]), (before["first"], before["born"]))
        self.assertEqual(self.editor.career_of(100)["rows"]["season"][0]["g"], 51)

    def test_refusals_change_nothing(self):
        before = self.editor.roster.db.to_bytes()
        for args in ((self.number("Pads"), 1986, ["bio"], 100), (self.number("Messier"), 1990, ["attributes"], 100),
                     (self.number("Messier"), 1984, [], 100), (self.number("Pads"), 1986, ["bio"])):
            with self.assertRaises(EditError):
                self.editor.import_person(*args)
        self.assertEqual(self.editor.roster.db.to_bytes(), before)

    def test_as_a_new_player(self):
        roster = self.editor.roster
        # The small roster's empty slot lacks the rows a real one has.
        self.assertEqual(roster._slots(False), [])
        for table, values in (("dSvy", {"wBIz": 500}), ("ZBac", {"vfEq": 9, "ykFq": 500})):
            table = roster.db.get_table(table)
            row = roster.db.new_record(table)
            for code, value in values.items():
                row.set(code, str(value))
            roster.db.replace_records(table, [*table.records, row])
        roster._skaters = roster._by_id("dSvy")
        pid = self.editor.import_person(self.number("Kid"), 1986, ["attributes"], same_age=True)
        self.assertEqual(pid, 500)
        self.editor.save()
        self.editor.open(roster.db.path)
        roster = self.editor.roster
        player = next(p for p in roster.players if p["id"] == 500)
        self.assertEqual((player["last"], player["pos"], player["born"], player["freeAgent"], player["nation"]),
                         ("Kid", "RW", "1998-02-28", True, "Russia"))
        self.assertEqual(player["weight"], 375)  # the most the game can hold
        self.assertEqual(roster.empty_slots, [])
        with self.assertRaises(EditError):
            self.editor.import_person(self.number("Kid"), 1986, ["bio"])


class ConvertTest(unittest.TestCase):
    def skills(self, place, stars, skill):
        values = dict.fromkeys(SKILLS, skill)
        return {**values, **dict.fromkeys(("g", "ld", "rd", "lw", "c", "rw"), 5), place: 20, "ability": stars, "potential": stars}

    def test_better_players_come_out_better(self):
        for place, number in (("c", 0), ("ld", 3), ("g", 4)):
            fringe, middle, star = (convert.overall(convert.convert(self.skills(place, stars, skill)), number)
                                     for stars, skill in ((1, 11), (3, 15), (5, 19)))
            self.assertTrue(fringe < middle < star <= 99, (place, fringe, middle, star))

    def test_the_middle(self):
        skater = convert.convert({**self.skills("c", 3, 15), "passing": 17, "puckhandling": 19, "strength": 15})
        self.assertEqual([skater[f"rating:{code}"] for code in ("AdEb", "dURo", "zXqY", "NvCi", "ZaRf")], [85, 90, 90, 96, 85])
        goalie = convert.convert({**self.skills("g", 3, 15), "glove": 19, "lowshots": 17, "gpassing": 13, "gpuckhandling": 20})
        self.assertEqual([goalie[f"rating:{code}"] for code in ("qrTD", "xuje", "RNMn", "dURo", "DjIk")], [96, 93, 90, 82, 88])

    def test_the_ends(self):
        speeds = [convert.convert(self.skills("c", 3, skill))["rating:AdEb"] for skill in (10, 14, 16, 20)]
        self.assertEqual(speeds, [78, 84, 88, 99])

    def test_discipline_follows_penalties(self):
        def rating(*season):
            person = {"goalie": False, "stats": {"season": [dict(zip(("year", "gp", "pim"), s)) for s in season]}}
            return convert.convert(self.skills("c", 3, 15), fhm_import.penalties(person, 1990))["rating:XqhS"]
        self.assertEqual(rating(), 85)
        self.assertEqual(rating((1990, 80, 40)), 85)
        # Too few games that year, so the one before counts. Later ones never do.
        self.assertEqual(rating((1989, 40, 80), (1990, 2, 0), (1991, 80, 0)), 72)

    def test_limits(self):
        for skill in (0, 30):
            for value in (v for k, v in convert.convert(self.skills("c", 5, skill)).items() if k.startswith("rating:")):
                self.assertTrue(36 <= value <= 99)

    def test_birthplaces(self):
        known = {9, 12, 47, 69, 76, 83}
        def state(region, *nations):
            return fhm_import._state({"region": region, "nations": list(nations)}, known)
        self.assertEqual(state("SK", "Canada"), 12)
        self.assertEqual(state("SK", "Sweden"), 69)
        self.assertEqual(state("ON", "England", "Canada"), 9)
        self.assertEqual(state("ENG", "Canada"), 83)
        self.assertEqual(state("SEO", "South Korea"), fhm_import.NOWHERE)


if __name__ == "__main__":
    unittest.main()
