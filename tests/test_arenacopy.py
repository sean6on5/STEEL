from editor import fields as f
from editor import rpsgl
from editor.gamefiles import FolderError, GameFiles
from editor.player_form import EditError
from editor.teamcopy import ArenaCopier
from tests.test_teamart import packed
from tests.test_teamcopy import Fixture

FROM, TO = 7, 8  # with art IDs 3 and 5


class ArenaCopyTest(Fixture):
    def copier(self):
        return ArenaCopier(self.roster, GameFiles(self.mod, self.original), FROM, TO)

    def items(self):
        return {item["key"]: item for group in self.copier().plan() for item in group["items"]}

    def setUp(self):
        super().setUp()
        self.put(self.original, "rendering/enviro/helmet_3.rpsgl", rpsgl.single("helmet_3", packed("DXT1", 16, 16, 4)))
        self.put(self.mod, "rendering/jumbotron/texlib_3.rpsgl", rpsgl.single("jumbotron_screen_1_3_0_cm", packed("DXT1", 16, 16, 7)))
        self.put(self.original, "rendering/particle/stadium_3.rvi", b"FX_3_glare")
        self.change(f.ARENAS, FROM, KRxJ=4, bEYE=11)
        self.change(f.ARENAS, TO, KRxJ=9)

    def test_everything(self):
        keys = [key for key, item in self.items().items() if item["ready"]]
        name, before = self.change(f.ARENAS, TO).get("bAFc"), bytes(self.change(f.ARENAS, FROM).raw)
        answer = self.copier().copy(keys)
        self.assertEqual((answer["files"], answer["replaced"]), (6, 1))
        files = self.files()
        self.assertEqual(files["rendering/stadium/stadium_5_container_0.rpsgl"], b"building 3")
        self.assertEqual(files["rendering/particle/stadium_5.rvi"], b"FX_3_glare")  # the effects it names are those of 3
        self.assertEqual((files["rendering/crowddata/crowd_5.cwd"], files["rendering/crowddata/crowd_5.dat"]), (b"seats 3", b"crowd 3"))
        self.assertEqual(self.name_in("rendering/enviro/helmet_5.rpsgl"), "helmet_5")
        self.assertEqual(self.name_in("rendering/jumbotron/texlib_5.rpsgl"), "jumbotron_screen_1_5_0_cm")
        self.assertIn("rendering/jumbotron/texlib_5.rpsgl.bak", files)
        self.assertEqual([self.number(f.ARENAS, TO, code) for code in ("hDRl", "bEYE", "KRxJ", "vfEq")], [5, 11, 4, TO])
        self.assertEqual(self.change(f.ARENAS, TO).get("bAFc"), name)
        self.assertEqual(bytes(self.change(f.ARENAS, FROM).raw), before)
        self.assertTrue(self.roster.db.dirty)
        self.assertFalse(self.items()["goal"]["ready"])

    def test_arenas_with_one_number(self):
        self.change(f.ARENAS, TO, hDRl=3)
        item = self.items()["building"]
        self.assertEqual((item["ready"], item["on"]), (True, False))
        self.assertIn("gives this arena its own", item["about"])
        before = self.files()
        self.copier().copy(["building"])
        art, now = self.number(f.ARENAS, TO, "hDRl"), self.files()
        self.assertNotIn(art, (3, 5))  # 5 has files in the mod
        self.assertEqual({path: now[path] for path in before}, before)
        self.assertEqual(now[f"rendering/crowddata/crowd_{art}.dat"], b"crowd 3")  # what wasn't ticked comes along

    def test_refusals(self):
        before = self.files()
        self.put(self.mod, "rendering/jumbotron/texlib_3.rpsgl", b"\x89RW4ps3 damaged")
        for keys in ([], ["nothing"], ["logos"], ["building", "screens", "goal"]):
            with self.subTest(keys), self.assertRaises(EditError):
                self.copier().copy(keys)
        with self.assertRaises(FolderError):
            ArenaCopier(self.roster, GameFiles(None, self.mod), FROM, TO).copy(["building"])
        for source in (TO, 99):
            with self.assertRaises(EditError):
                ArenaCopier(self.roster, GameFiles(self.mod), source, TO)
        self.assertEqual({**self.files(), "rendering/jumbotron/texlib_3.rpsgl": b""}, {**before, "rendering/jumbotron/texlib_3.rpsgl": b""})
        self.assertEqual(self.number(f.ARENAS, TO, "KRxJ"), 9)
