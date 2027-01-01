import tempfile
import unittest
from pathlib import Path

from editor import fields as f
from editor import rpsgl, teamart
from editor.gamefiles import ART, FolderError, GameFiles
from editor.player_form import EditError
from editor.roster import Roster
from editor.teamcopy import Copier
from tests.make_roster import write_roster
from tests.test_gamefiles import language
from tests.test_teamart import CLEAR, menu, packed

FROM, TO = 0, 1  # Edmonton, with art ID 11, and Oulu, which gets art ID 12


class Fixture(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.mod, self.original = Path(folder.name) / "mod", Path(folder.name) / "original"
        self.path = write_roster(Path(folder.name) / "Roster.db")
        self.roster = Roster(str(self.path))
        table = self.roster.db.get_table(f.ARENAS)
        rink = self.roster.db.new_record(table)
        for code, value in {"vfEq": 8, "bAFc": "Raksila", "hDRl": 5, "bEYE": 12}.items():
            rink.set(code, str(value))
        self.roster.db.replace_records(table, [*table.records, rink])
        jerseys = self.roster.db.get_table(f.JERSEYS)
        full, blank = jerseys.records, self.roster.db.new_record(jerseys)
        self.roster.db.replace_records(jerseys, [*full, *[blank] * 9])  # makes room
        self.roster.db.replace_records(jerseys, full)
        self.change(f.TEAMS, TO, lOnr=12, buDa=8)
        self.roster.arenas = self.roster._read_arenas()
        self.put(self.mod, "fe/loc/nhl_eng_us.db", language({"VINTAGE_0_11_4": "Heritage", "OTHER": "0123456789"}))
        self.put(self.original, f"{ART}/teamlogos/t11.big", menu(8, CLEAR))
        self.put(self.mod, "rendering/icesurface/centerlogo_11_cm.rpsgl", rpsgl.single("centerlogo_11_cm", packed("DXT1", 16, 16, 5)))
        self.put(self.mod, "rendering/stadium/stadium_3_container_0.rpsgl", b"building 3")
        self.put(self.mod, "rendering/crowddata/crowd_3.dat", b"crowd 3")
        self.put(self.original, "rendering/crowddata/crowd_3.cwd", b"seats 3")
        self.put(self.mod, "rendering/jumbotron/texlib_5.rpsgl", rpsgl.single("jumbotron_screen_0_5_0_cm", packed("DXT1", 16, 16, 6)))
        for cut, variant in ((1, 0), (1, 1), (0, 4)):
            self.put(self.mod, f"rendering/sock/sock_{cut}_11_{variant}_cm.rpsgl",
                     rpsgl.single(f"sock_{cut}_11_{variant}_cm", packed("DXT1", 16, 8, 1 + variant)))

    def change(self, table, number, **values):
        record = next(r for r in self.roster.db.get_table(table).records if r.get_int("vfEq") == number)
        for code, value in values.items():
            record.set(code, str(value))
        return record

    @staticmethod
    def put(root, path, data):
        path = root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def files(self):
        return {p.relative_to(self.mod).as_posix(): p.read_bytes() for p in self.mod.rglob("*") if p.is_file()}

    def jerseys(self, team=TO):
        return [(j["cut"], j["art"], j["variant"]) for j in self.roster.team_data.jerseys(team)]

    def number(self, table, number, code):
        return next(r for r in self.roster.db.get_table(table).records if r.get_int("vfEq") == number).get_int(code)

    def name_in(self, path):
        return rpsgl.textures((self.mod / path).read_bytes())[0].name


class TeamCopyTest(Fixture):
    def copier(self, keep=False):
        return Copier(self.roster, GameFiles(self.mod, self.original), FROM, TO, keep)

    def items(self, keep=False):
        return {item["key"]: item for group in self.copier(keep).plan() for item in group["items"]}

    def test_files_go_under_the_other_teams_numbers(self):
        before = self.files()
        answer = self.copier().copy(["logos", "center", "building", "crowddata"])
        self.assertEqual((answer["files"], answer["replaced"]), (5, 0))
        self.assertEqual((self.mod / f"{ART}/teamlogos/t12.big").read_bytes(), menu(8, CLEAR))
        self.assertEqual(self.name_in("rendering/icesurface/centerlogo_12_cm.rpsgl"), "centerlogo_12_cm")
        self.assertEqual((self.mod / "rendering/stadium/stadium_5_container_0.rpsgl").read_bytes(), b"building 3")
        self.assertEqual((self.mod / "rendering/crowddata/crowd_5.dat").read_bytes(), b"crowd 3")
        self.assertEqual((self.mod / "rendering/crowddata/crowd_5.cwd").read_bytes(), b"seats 3")
        now = self.files()
        self.assertEqual({path: now[path] for path in before}, before)
        self.assertEqual((self.number(f.TEAMS, TO, "lOnr"), self.number(f.ARENAS, 8, "hDRl")), (12, 5))
        self.assertEqual(self.copier().copy(["crowddata"])["replaced"], 2)
        self.assertTrue((self.mod / "rendering/crowddata/crowd_5.dat.bak").exists())

    def test_a_shared_number_is_left_alone(self):
        self.change(f.TEAMS, 2, lOnr=12)
        self.put(self.mod, "rendering/icesurface/centerlogo_12_cm.rpsgl", rpsgl.single("centerlogo_12_cm", packed("DXT1", 16, 16, 9)))
        self.put(self.mod, "rendering/crowd/team_12_0_cm.rpsgl", rpsgl.single("team_12_0_cm", packed("DXT1", 16, 16, 9)))
        before = self.files()
        self.copier().copy(["center"])
        art = self.number(f.TEAMS, TO, "lOnr")
        self.assertNotIn(art, (0, 11, 12, 400))
        self.assertEqual(self.number(f.TEAMS, 2, "lOnr"), 12)
        now = self.files()
        self.assertEqual({path: now[path] for path in before}, before)
        self.assertEqual(self.name_in(f"rendering/icesurface/centerlogo_{art}_cm.rpsgl"), f"centerlogo_{art}_cm")
        self.assertIn(f"rendering/crowd/team_{art}_0_cm.rpsgl", now)  # what wasn't chosen comes along from the old number

    def test_crowd_data_needs_both_files(self):
        self.assertIn("crowd_3.cwd and crowd_3.dat, renamed to crowd_5.cwd and crowd_5.dat", self.items()["crowddata"]["about"])
        self.assertTrue(self.items()["crowddata"]["on"])
        (self.original / "rendering/crowddata/crowd_3.cwd").unlink()
        item = self.items()["crowddata"]
        self.assertEqual((item["ready"], item["on"]), (False, False))
        self.assertIn("don't have crowd_3.cwd", item["about"])

    def test_a_shared_building_number_brings_the_crowd(self):
        table = self.roster.db.get_table(f.ARENAS)
        other = self.roster.db.new_record(table)
        for code, value in {"vfEq": 9, "bAFc": "Other", "hDRl": 5}.items():
            other.set(code, str(value))
        self.roster.db.replace_records(table, [*table.records, other])
        self.roster.arenas = self.roster._read_arenas()
        self.copier().copy(["building", "crowddata"])
        art = self.number(f.ARENAS, 8, "hDRl")
        self.assertNotEqual(art, 5)
        self.assertEqual([(self.mod / f"rendering/crowddata/crowd_{art}{end}").read_bytes() for end in (".cwd", ".dat")], [b"seats 3", b"crowd 3"])
        self.assertFalse((self.mod / "rendering/crowddata/crowd_5.dat").exists())

    def test_enviro_and_jumbotron_come_with_the_building(self):
        self.assertIn("don't have helmet_3.rpsgl", self.items()["enviro"]["about"])
        self.assertFalse(self.items()["enviro"]["ready"])
        self.put(self.original, "rendering/enviro/helmet_3.rpsgl", rpsgl.single("helmet_3", packed("DXT1", 16, 16, 4)))
        screens = rpsgl.renamed((self.mod / "rendering/jumbotron/texlib_5.rpsgl").read_bytes(), lambda _: "jumbotron_screen_1_3_0_cm")
        self.put(self.mod, "rendering/jumbotron/texlib_3.rpsgl", screens)
        items = self.items()
        for key, was, now in (("enviro", "helmet_3", "helmet_5"), ("screens", "texlib_3", "texlib_5")):
            self.assertEqual((items[key]["on"], items[key]["with"]), (True, "building"))
            self.assertIn(f"{was}.rpsgl, renamed to {now}.rpsgl", items[key]["about"])
        self.assertIsNone(items["building"]["with"])
        self.copier().copy(["building", "enviro", "screens"])
        self.assertEqual(self.name_in("rendering/enviro/helmet_5.rpsgl"), "helmet_5")
        self.assertEqual(self.name_in("rendering/jumbotron/texlib_5.rpsgl"), "jumbotron_screen_1_5_0_cm")

    def test_teams_with_the_same_art(self):
        self.change(f.TEAMS, TO, lOnr=11)
        item = self.items()["center"]
        self.assertEqual((item["ready"], item["on"]), (True, False))
        self.copier().copy(["center"])
        self.assertNotEqual(self.number(f.TEAMS, TO, "lOnr"), 11)

    def test_one_arena(self):
        self.change(f.TEAMS, TO, buDa=7)
        self.assertNotIn("building", self.items())
        self.change(f.TEAMS, TO, buDa=8)
        self.change(f.TEAMS, 2, buDa=8)
        self.assertEqual((self.items()["building"]["ready"], self.items()["building"]["on"]), (True, False))

    def test_numbers(self):
        self.assertEqual((self.items()["line"]["on"], "tunnel" in self.items()), (True, False))  # this roster has no tunnels
        self.copier().copy(["line"])
        self.assertEqual(self.number(f.ARENAS, 8, "bEYE"), 11)
        self.assertFalse(self.items()["line"]["ready"])

    def test_jerseys(self):
        keys = [key for key in self.items() if key.startswith("jersey:")]
        self.assertEqual(self.items()[keys[2]]["title"], "Heritage")
        copier = self.copier()
        copier.copy(keys)
        self.assertEqual(self.jerseys(), [(1, 400, 0), (1, 12, 0), (1, 12, 1), (0, 12, 4)])
        jerseys = self.roster.team_data.jerseys(TO)
        self.assertEqual([(j["called"], j["default"], j["light"], j["helmetLogo"]) for j in jerseys],
                         [(0, False, False, False), (0, True, False, True), (1, True, True, True), (6, False, False, False)])
        self.assertEqual(self.name_in("rendering/sock/sock_0_12_4_cm.rpsgl"), "sock_0_12_4_cm")
        self.assertEqual(copier.game.editable_loc().find(["VINTAGE_0_12_4"]), {"VINTAGE_0_12_4": "Heritage"})
        self.assertEqual(self.jerseys(FROM), [(1, 11, 0), (1, 11, 1), (0, 11, 4)])

    def test_own_jerseys_are_replaced_or_kept(self):
        self.roster.team_data.add_jersey(TO, 1, 12, 0)
        self.put(self.mod, "rendering/sock/sock_1_12_0_cm.rpsgl", rpsgl.single("sock_1_12_0_cm", packed("DXT1", 16, 8, 99)))
        key = next(key for key in self.items() if key.startswith("jersey:"))
        self.assertIn("Replaces", self.items()[key]["about"])
        self.assertIn("New", self.items(keep=True)[key]["about"])
        self.copier(keep=True).copy([key])
        self.assertEqual(self.jerseys(), [(1, 400, 0), (1, 12, 0), (1, 12, 2)])  # 1 is for the source's own number 1
        self.assertEqual(self.copier().copy([key])["replaced"], 1)

    def test_jerseys_of_others_are_never_replaced(self):
        for team, reason in ((2, "another team's"), (None, "only in the mod's files")):
            with self.subTest(reason):
                self.setUp()
                if team:
                    self.roster.team_data.add_jersey(team, 1, 12, 0)
                self.put(self.mod, "rendering/sock/sock_1_12_0_cm.rpsgl", b"theirs")
                self.copier().copy([key for key in self.items() if key.startswith("jersey:")])
                self.assertEqual((self.mod / "rendering/sock/sock_1_12_0_cm.rpsgl").read_bytes(), b"theirs")
                self.assertNotIn((1, 12, 0), self.jerseys())
                self.assertEqual(len(self.jerseys()), 4)

    def test_equipment(self):
        spare = self.roster.db.get_table(f.TEAM_GEAR)
        for _ in range(8):
            self.roster.db.replace_records(spare, [*spare.records, self.roster.db.new_record(spare)])
        teams = self.roster.team_data
        teams.add_gear(TO, "gloves")
        away = [key for key in self.items() if key.startswith("jersey:")][1]
        self.copier().copy(["gloves", "masks", "colors", away])
        sets = teams.gear(TO)["gloves"]["sets"]
        self.assertEqual(sorted((s["variant"] is not None, s["variant"] or 0, s["cut"] is not None, s["only"] or 0) for s in sets),
                         [(False, 0, False, 0), (False, 0, False, 11), (False, 0, True, 0), (True, 1, False, 0)])
        def colors(team):
            return sorted(s["colors"] for s in teams.gear(team)["gloves"]["sets"])
        self.assertEqual(colors(TO), colors(FROM))
        data, theirs = teams.data(TO), teams.data(FROM)
        self.assertEqual([data[key] for key in ("color:0", "color:1", "mask:0:starter", "mask:0:backup")],
                         [theirs[key] for key in ("color:0", "color:1", "mask:0:starter", "mask:0:backup")])
        self.assertEqual(data["name"], "Oulun Kärpät")

    def test_refusals_change_nothing(self):
        self.put(self.mod, "rendering/icesurface/centerlogo_11_cm.rpsgl", b"\x89RW4ps3 damaged")
        files, tables = self.files(), [bytes(r.raw) for name in (f.TEAMS, f.TEAM_GEAR, f.JERSEYS) for r in self.roster.db.get_table(name).records]
        jersey = next(key for key in self.items() if key.startswith("jersey:"))
        for keys in ([], ["banner"], ["nothing"], ["building", jersey, "center"], ["building", "gloves"]):
            with self.subTest(keys), self.assertRaises(EditError):
                self.copier().copy(keys)
        with self.assertRaises(FolderError):
            Copier(self.roster, GameFiles(None, self.mod), FROM, TO).copy(["building"])
        with self.assertRaises(EditError):
            Copier(self.roster, GameFiles(self.mod), TO, TO)
        self.assertEqual(self.files(), files)
        self.assertEqual([bytes(r.raw) for name in (f.TEAMS, f.TEAM_GEAR, f.JERSEYS) for r in self.roster.db.get_table(name).records], tables)


if __name__ == "__main__":
    unittest.main()
